#!/usr/bin/env bash
# Operate the Ferrata LEZ testnet on AWS from a workstation with the AWS CLI v2 (credentials from `aws login`),
# region us-east-1. Everything it creates is tagged Project=ferrata-testnet. No SSH: commands go over SSM.
#
#   deploy.sh stack [TYPE]       create the CloudFormation stack (stack.yaml), or update it keeping the AMI
#   deploy.sh bundle             this repository (git archive HEAD), the program binaries and, when given, the site
#                                bundle and RISC Zero's recursion_zkr.zip to the artifact bucket (bundle/)
#   deploy.sh provision          on the host: base, fetch, toolchain, build-zone, build-ferrata, build-explorer
#                                (provision.sh), detached; then `deploy.sh run install`
#   deploy.sh run STAGE...       one provision.sh stage on the host and its output (install, fetch, build-ferrata, ...)
#   deploy.sh programs STEP      deploy-programs.sh plan | fund | run | handover | publish | verify on the host
#                                (handover: the updater and attest-monitor under systemd; run it before `resize`)
#   deploy.sh resize TYPE        the steady-state instance type (stop/start; same address, volumes, state)
#   deploy.sh status             the stack's outputs and the network's status.json
#   deploy.sh sh 'COMMAND'       one root command on the host (SSM), its output
#
# PROGRAMS_DIR: the four program binaries (ferrata_lez.bin, ferrata_bridge_b1.bin on rc3 or ferrata_bridge.bin on v0.4.0
# and v0.4.1, ferrata_holdings.bin, ferrata_consumer.bin), each checked against docs/image-ids.md before upload
# (scripts/reproduce-image-ids.sh builds them); on v0.4.0 also V040-REDEPLOY §3.6's ferrata_names.bin, ferrata_msg.bin
# and ferrata_msg_v2.bin, each against lez/results/v0.4.0/ids-v0.4.0.tsv; on v0.4.1 the same seven against
# lez/results/v0.4.1/ids-v0.4.1.tsv.
# ART_DIR (v0.4.0 and v0.4.1, required): the gated host artifacts (V040-REDEPLOY §2.0's --art): ferrata, ferrata-gasdrop
# and seqnet-fund (installed to /opt/ferrata/bin) and gasdrop.bin (to /opt/ferrata/programs) by provision.sh fetch;
# refused unless v040-gates.py's host-binaries gate passes on ART_DIR (committed build records, gasdrop_31, ferrata's
# typed key) — on v0.4.1 with --tag v0.4.1, against v0.4.1's own records, which the gate refuses (naming them) until a
# v0.4.1 build record is committed: never v0.4.0's.
# WEB_TGZ (optional): the site bundle install-web.sh takes (README: Artifacts); fetched to /opt/ferrata/web.tar.gz.
# FERRATA_LEZ_TAG: LEZ v0.4.0-rc3 (default), v0.4.0 or v0.4.1, forwarded to the host's provision and program commands.
# RECURSION_ZKR (optional): RISC Zero v3.0.5's src/recursion_zkr.zip (sha256 744b999f...), for build-explorer when
# RISC Zero's own URL refuses the host (it did: 403); provision passes the bucket to the stages as FERRATA_BUCKET.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
. "$HERE/lez-tag.sh"
REPO="$(cd "$HERE/../.." && pwd)"
STACK="${STACK:-ferrata-testnet}"
export AWS_REGION="${AWS_REGION:-us-east-1}"
out() { aws cloudformation describe-stacks --stack-name "$STACK" --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue" --output text; }
ssm() { # ssm 'commands' [timeout]: run as root on the host, print stdout/stderr
  local id cid
  id="$(out InstanceId)"
  cid="$(aws ssm send-command --instance-ids "$id" --document-name AWS-RunShellScript --timeout-seconds 600 \
      --parameters "$(python3 -I -c 'import json,sys; print(json.dumps({"commands":[sys.argv[1]],"executionTimeout":[sys.argv[2]]}))' "$1" "${2:-3600}")" \
      --query Command.CommandId --output text)"
  # Polled until it ends, up to its own timeout (AWS CLI's waiter gives up after 100 s; `programs run` takes ~2 h).
  local st deadline=$(( $(date +%s) + ${2:-3600} + 120 ))
  while :; do
    st="$(aws ssm get-command-invocation --command-id "$cid" --instance-id "$id" --query Status --output text 2>/dev/null || echo Pending)"
    case "$st" in Pending|InProgress|Delayed) ;; *) break ;; esac
    [ "$(date +%s)" -lt "$deadline" ] || break
    sleep 10
  done
  aws ssm get-command-invocation --command-id "$cid" --instance-id "$id" --query '[Status,StandardOutputContent,StandardErrorContent]' --output text
  # the command's own end, not the CLI's: a Failed, Cancelled or TimedOut run fails this call
  [ "$st" = Success ] || { echo "deploy.sh: the host's command ended $st" >&2; return 1; }
}

case "${1:-}" in
  stack)
    type="${2:-c7i.8xlarge}"
    if aws cloudformation describe-stacks --stack-name "$STACK" > /dev/null 2>&1; then
      aws cloudformation deploy --stack-name "$STACK" --template-file "$HERE/stack.yaml" --capabilities CAPABILITY_IAM \
        --parameter-overrides InstanceType="$type" AmiId="$(aws cloudformation describe-stacks --stack-name "$STACK" \
          --query "Stacks[0].Parameters[?ParameterKey=='AmiId'].ParameterValue" --output text)" --tags Project=ferrata-testnet
    else
      ami="$(aws ssm get-parameter --name /aws/service/canonical/ubuntu/server/24.04/stable/current/amd64/hvm/ebs-gp3/ami-id --query Parameter.Value --output text)"
      aws cloudformation deploy --stack-name "$STACK" --template-file "$HERE/stack.yaml" --capabilities CAPABILITY_IAM \
        --parameter-overrides InstanceType="$type" AmiId="$ami" --tags Project=ferrata-testnet
    fi
    aws cloudformation describe-stacks --stack-name "$STACK" --query 'Stacks[0].Outputs' --output table ;;
  bundle)
    # on v0.4.0 and v0.4.1 the gated host artifacts are required: checked before anything is asked of AWS or written
    if [ "$LEZ_TAG" = v0.4.0 ] || [ "$LEZ_TAG" = v0.4.1 ]; then : "${ART_DIR:?ART_DIR: the gated $LEZ_TAG host artifacts (ferrata, ferrata-gasdrop, seqnet-fund, gasdrop.bin; V040-REDEPLOY §2.0 --art)}"; fi
    bucket="$(out ArtifactBucketName)"; tmp="$(mktemp -d "${TMPDIR:-$REPO/..}/ferrata-bundle.XXXX")"
    trap 'rm -rf "$tmp"' EXIT   # the repository's archive and the tarballs, on success or failure
    git -C "$REPO" archive --format=tar.gz -o "$tmp/ferrata-src.tar.gz" HEAD
    P="${PROGRAMS_DIR:?PROGRAMS_DIR: the four program binaries}"
    if [ "$LEZ_TAG" = v0.4.0 ]; then
      A="${ART_DIR:?ART_DIR: the gated v0.4.0 host artifacts (ferrata, ferrata-gasdrop, seqnet-fund, gasdrop.bin; V040-REDEPLOY §2.0 --art)}"
      # lez/results/v0.4.0/ids-v0.4.0.tsv: the four programs built with v0.4.0 selected (risc0 3.1.0); the bridge is
      # this tree's ferrata_bridge (0x7e39359d…), not rc3's B1 build; then §3.6's other three
      progs=(ferrata_lez.bin ferrata_bridge.bin ferrata_holdings.bin ferrata_consumer.bin ferrata_names.bin ferrata_msg.bin
             ferrata_msg_v2.bin)
      sums=(66466e83abdfecfca097690b05c5e45eb8ed50bb4f9f5536ca8a02bd9550e761 6c943d7f71392b93bf85073a11341f4e8cfe1287af5b04b54ad6d99cdf7328c9
            eacdb5db3149860457f5592c4200dc115345df408bdeec3da06f10cd53bf9298 6fc67c84d1d9fa8441addc2f919d370bb4f45c3eea96137643bc5f3205e04388
            9f7645c4ac2ba0236c7a71b2dab11052748c0f582f1da68c3c0d1c0d310d39c8 0bb512045eb65a8c0bb90f7a9a1329b11584f78a3827d48b470f6497dbe268b8
            df1f18aa682427baeb1e516a1c173c7a5f22fbaa33de8c6ed1aacdbdcaade3c4)
    elif [ "$LEZ_TAG" = v0.4.1 ]; then
      # lez/results/v0.4.1/ids-v0.4.1.tsv: the same seven guests built with v0.4.1 selected (every id new; the bridge is
      # this tree's program, not rc3's B1 build)
      A="${ART_DIR:?ART_DIR: the gated v0.4.1 host artifacts (ferrata, ferrata-gasdrop, seqnet-fund, gasdrop.bin; V040-REDEPLOY §2.0 --art)}"
      progs=(ferrata_lez.bin ferrata_bridge.bin ferrata_holdings.bin ferrata_consumer.bin ferrata_names.bin ferrata_msg.bin
             ferrata_msg_v2.bin)
      sums=(40a53a3cbcb10af6e5e24bfc3419eecdb17d91bb47e2742ae2449b8be241b7b4 7d07e586dbd5c968c94790e3809533b10e4a486da7068554d133043d80b2c031
            ba187ad5cd70ab31ea8b906b974fbed549f5238adb66f1061f0c22b1a26457c9 61b5a67b003c2b91bcb3f449d2039d1e9ba6c412dc354ccc87707fa2bab9a660
            66087514702aa10a60d1af596312b90ebbc264e1e3d5a21a5d3cea6dc30e146c a17b319fd2b97fedb19299d1b7c4068d8ca29dca476d147de84aa6d2f75c4bba
            d24624dfeae1df0138858dc066ec3693c478a0105f014098fe195bf0fe787024)
    else
      # docs/image-ids.md: the four programs' sha256s (each file must have its own).
      progs=(ferrata_lez.bin ferrata_bridge_b1.bin ferrata_holdings.bin ferrata_consumer.bin)
      sums=(ddfde69bea89a5b882f55266fcb4b7c887df7debc1c9d4972d8ebea5a72eaad9 537cbe7a4c6900419b54e556b9741a9e37d86adf53f5e65683aa2b22c8e9a036
            504a67c071a103b5d99de10163ae97f925151b09b59c49048e50f3d315b710c5 d02e4aa394f73702fec3e9983f32e8c9743dbaa1a41d2d705fc06f1b63e94ca5)
    fi
    ( cd "$P" && for i in "${!progs[@]}"; do printf '%s  %s\n' "${sums[$i]}" "${progs[$i]}"; done > SHA256SUMS \
      && sha256sum -c SHA256SUMS && tar -czf "$tmp/programs.tar.gz" "${progs[@]}" SHA256SUMS )
    if [ "$LEZ_TAG" = v0.4.0 ]; then   # the host artifacts: the gate's checks, then one tarball with their sums
      python3 -I "$HERE/v040-gates.py" --root "$REPO" --art "$A" --only host-binaries \
        || { echo "deploy.sh bundle: ART_DIR $A does not pass the host-binaries gate" >&2; exit 1; }
      mkdir "$tmp/art"; cp "$A/ferrata" "$A/ferrata-gasdrop" "$A/seqnet-fund" "$A/gasdrop.bin" "$tmp/art/"
      ( cd "$tmp/art" && sha256sum ferrata ferrata-gasdrop seqnet-fund gasdrop.bin > SHA256SUMS \
        && tar -czf "$tmp/host-art.tar.gz" ferrata ferrata-gasdrop seqnet-fund gasdrop.bin SHA256SUMS )
    elif [ "$LEZ_TAG" = v0.4.1 ]; then
      # as v0.4.0's, the gate on v0.4.1's own records: it refuses, naming them, until a v0.4.1 build record is
      # committed (v0.4.0's are builds against LEZ v0.4.0, not a v0.4.1 host's; rc3 has none), so nothing is packed
      # or uploaded until one is — never v0.4.0's or rc3's
      python3 -I "$HERE/v040-gates.py" --root "$REPO" --tag v0.4.1 --art "$A" --only host-binaries \
        || { echo "deploy.sh bundle: ART_DIR $A does not pass the host-binaries gate (LEZ v0.4.1's records)" >&2; exit 1; }
      mkdir "$tmp/art"; cp "$A/ferrata" "$A/ferrata-gasdrop" "$A/seqnet-fund" "$A/gasdrop.bin" "$tmp/art/"
      ( cd "$tmp/art" && sha256sum ferrata ferrata-gasdrop seqnet-fund gasdrop.bin > SHA256SUMS \
        && tar -czf "$tmp/host-art.tar.gz" ferrata ferrata-gasdrop seqnet-fund gasdrop.bin SHA256SUMS )
    fi
    aws s3 cp "$tmp/ferrata-src.tar.gz" "s3://$bucket/bundle/ferrata-src.tar.gz"
    aws s3 cp "$tmp/programs.tar.gz" "s3://$bucket/bundle/programs.tar.gz"
    if [ "$LEZ_TAG" = v0.4.0 ] || [ "$LEZ_TAG" = v0.4.1 ]; then aws s3 cp "$tmp/host-art.tar.gz" "s3://$bucket/bundle/host-art.tar.gz"; fi
    if [ -n "${WEB_TGZ:-}" ]; then aws s3 cp "$WEB_TGZ" "s3://$bucket/bundle/web.tar.gz"; fi
    if [ -n "${RECURSION_ZKR:-}" ]; then
      echo "744b999f0a35b3c86753311c7efb2a0054be21727095cf105af6ee7d3f4d8849  $RECURSION_ZKR" | sha256sum -c - \
        && aws s3 cp "$RECURSION_ZKR" "s3://$bucket/bundle/recursion_zkr.zip"
    fi
    rm -rf "$tmp" ;;
  provision)
    bucket="$(out ArtifactBucketName)"; vol="$(out DataVolumeId)"
    ssm "set -e; command -v aws >/dev/null || snap install aws-cli --classic
mkdir -p /opt/ferrata/src/ferrata /var/log/ferrata; aws s3 cp --only-show-errors s3://$bucket/bundle/ferrata-src.tar.gz /opt/ferrata/src.tgz
tar -xzf /opt/ferrata/src.tgz -C /opt/ferrata/src/ferrata; install -m 755 /opt/ferrata/src/ferrata/deploy/testnet/provision.sh /opt/ferrata/provision.sh
install -m 644 /opt/ferrata/src/ferrata/deploy/testnet/lez-tag.sh /opt/ferrata/lez-tag.sh
systemd-run --unit=ferrata-chain --collect -E FERRATA_BUCKET=$bucket -E FERRATA_LEZ_TAG=$LEZ_TAG /bin/bash -c 'P=/opt/ferrata/provision.sh; for s in \"base $vol\" \"fetch $bucket\" toolchain build-zone build-ferrata build-explorer; do \$P \$s || exit 1; done'
echo started" 120 ;;
  run) shift
    # On v0.4.0 and v0.4.1 the host's /opt/ferrata/provision.sh may predate lez-tag.sh (installed by an rc3
    # `provision`, which fetches and selects rc3 whatever the tag): its fetch brings this tree, whose provision.sh and
    # lez-tag.sh then replace it, and fetch runs again with them (the tag's LEZ clone and lez-select.sh); a failed stage
    # stops the run. On rc3 the command is what it was.
    pre=""
    if [ "$LEZ_TAG" = v0.4.0 ] || [ "$LEZ_TAG" = v0.4.1 ]; then
      pre="/opt/ferrata/provision.sh fetch $(out ArtifactBucketName) >/dev/null && install -m 755 /opt/ferrata/src/ferrata/deploy/testnet/provision.sh /opt/ferrata/provision.sh && install -m 644 /opt/ferrata/src/ferrata/deploy/testnet/lez-tag.sh /opt/ferrata/lez-tag.sh && "
    fi
    if [ -n "$pre" ]; then   # v0.4.0, v0.4.1: a failed stage stops the run (pipefail through tail, and the loop exits)
      ssm "set -o pipefail; ${pre}FERRATA_LEZ_TAG=$LEZ_TAG /opt/ferrata/provision.sh fetch $(out ArtifactBucketName) >/dev/null && for s in $*; do FERRATA_LEZ_TAG=$LEZ_TAG /opt/ferrata/src/ferrata/deploy/testnet/provision.sh \$s 2>&1 | tail -n 40 || exit 1; done"
    else
      ssm "${pre}FERRATA_LEZ_TAG=$LEZ_TAG /opt/ferrata/provision.sh fetch $(out ArtifactBucketName) >/dev/null && for s in $*; do FERRATA_LEZ_TAG=$LEZ_TAG /opt/ferrata/src/ferrata/deploy/testnet/provision.sh \$s 2>&1 | tail -n 40; done"
    fi ;;
  programs) ssm "FERRATA_LEZ_TAG=$LEZ_TAG /opt/ferrata/src/ferrata/deploy/testnet/deploy-programs.sh ${2:?plan|fund|run|handover|publish|verify}" 7200 ;;
  resize) "$0" stack "${2:?instance type}" ;;
  status)
    aws cloudformation describe-stacks --stack-name "$STACK" --query 'Stacks[0].Outputs' --output table
    curl -fsS "https://$(out Hostname)/status/status.json" | python3 -I -m json.tool | head -n 60 ;;
  sh) ssm "${2:?command}" ;;
  *) sed -n '2,/^set -euo/p' "$0" | sed '$d' | sed 's/^# \{0,1\}//'; exit 2 ;;
esac
