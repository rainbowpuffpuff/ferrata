.pragma library
// What each step makes public, and what the user's current choices would leak (RFP-022 U.05-U.07).
// Sources: the proposal's §B6 field table and docs/privacy/RESULTS.md (the privacy suite measured the
// default path); the residual correlations are those docs/trust.md lists.

var STEPS = {
    deposit: {
        title: "Deposit (Ethereum)",
        publicEth: ["your depositor address", "the token", "the denomination and its fees", "the time", "the commitment C (random-looking)"],
        publicLez: [],
        hidden: ["the LEZ account that will receive the tokens (C commits to it)", "which later claim spends it"]
    },
    claim: {
        title: "Claim (LEZ)",
        publicEth: [],
        publicLez: ["the nullifier N (fresh randomness)", "the denomination", "which imported root was read", "a public destination and its balance, if you chose one"],
        hidden: ["which deposit is claimed (no leaf index, no depositor)", "a private destination and its balance"]
    },
    burn: {
        title: "Burn (LEZ)",
        publicEth: [],
        publicLez: ["the burn note: token, denomination, r, the recipient encrypted (c_out)", "the holder account, if it is public"],
        hidden: ["the Ethereum recipient (encrypted to you)", "a private holder and its balance"]
    },
    release: {
        title: "Release (Ethereum)",
        publicEth: ["the recipient address", "the token and amount", "NOut (fresh randomness)", "the burn root used", "the time", "the relayer that sent it (it pays the gas)"],
        publicLez: [],
        hidden: ["which burn is released (no burn index)", "the LEZ holder"]
    }
};

// A step's table for the path the view is on. `ownRelease`: the release is sent from the user's own release account
// (the module's path through Logos Core's send stack), not by a relayer: that account, not a relayer, is public.
function step(name, ownRelease) {
    var s = STEPS[name];
    if (name !== "release" || !ownRelease) return s;
    return {
        title: s.title,
        publicEth: ["the recipient address", "the token and amount", "NOut (fresh randomness)", "the burn root used", "the time",
                    "the account that sent it: on this path your own release account (it pays the gas; your releases from it are linked to each other, but not to your depositor address unless you fund it from there, or from an account linked to it)"],
        publicLez: s.publicLez,
        hidden: s.hidden
    };
}

// Who pays a private claim's and burn's LEZ fee (RFP-022 U.05's fee-payer correlation, Priv.7). By default a relayer's
// gas drop (`relayer` true): the network's gas-drop relayer, which the module's chain service reads from its sequencer's
// origin as the `ferrata` tool does (cli/src/flow.rs, its `fee payer:` lines; EVIDENCE row 258), in the tool's words
// about what the relayer learns (GAS_DROP; tests/privacy-test.mjs holds them to flow.rs's). The view also shows the
// module's own line for the claim it would send (`gas_drop`). Opted out (the box unchecked and acknowledged: the tool's
// --no-gas-drop), with no relayer published, or for a plaintext claim, the user's own account pays (OWN_FEE).
var GAS_DROP = "Gas drop (on by default, as in the ferrata tool): a fresh one-time private account, credited (sealed) by the network's gas-drop relayer, pays the LEZ fee and is swept in the claim's proof; the claim names that relayer, so the deposit's registered relay fee is paid to it; the relayer learns a time, that account and the address you post from, never which deposit. A later burn pays from what that credit left; nothing is asked of any relayer for it.";
var OWN_FEE = "Your own account pays the claim's LEZ fee (the private account that proves a private claim; a plaintext claim's public account): its native LEZ came from somewhere (a faucet, a purchase or another account of yours), which can link the claim to you. A relayer's gas drop avoids that for a private claim and burn (on by default when the network publishes a relayer, as in the ferrata tool).";
var OWN_BURN_FEE = "Your own private account pays the burn's LEZ fee: its native LEZ came from somewhere (a faucet, a purchase or another account of yours), which can link the burn to you. A claim's gas drop leaves enough in its one-time account to pay a burn (on by default).";

// level: 0 fine, 1 a correlation the user accepts, 2 a direct link. `relayer`: a relayer's gas drop pays a private
// claim's LEZ fee (the view's box, on by default, and the network publishes a relayer).
function leaks(c) {
    var out = [];
    out.push({ level: 0, text: "Fixed denomination: your deposit looks like every other deposit of " + c.denominationText + "." });
    if (c.kind === "private")
        out.push({ level: 0, text: "Private destination: the receiving account and its balance stay private on LEZ." });
    else
        out.push({ level: 2, text: "Public destination: the account and its balance become public on LEZ when claimed; anyone can see it received " + c.denominationText + " at that time." });
    if (c.delay)
        out.push({ level: 0, text: "Delayed claim: held for " + c.delayHours + " h, so the claim's time does not point at your deposit." });
    else
        out.push({ level: 1, text: "No delay: a claim minutes after a deposit narrows the deposits it could be to those made just before." });
    if (c.relayer)
        out.push({ level: 0, text: GAS_DROP });
    else
        out.push({ level: 1, text: OWN_FEE });
    if (c.account >= 8)
        out.push({ level: 2, text: "Account /" + c.account + " is outside the recovery window (8): a restored wallet would not find it." });
    return out;
}

function exposure(list) {
    var worst = 0;
    for (var i = 0; i < list.length; i++) worst = Math.max(worst, list[i].level);
    return worst === 0 ? "Minimal: only the residual correlations (token, denomination, time)"
         : worst === 1 ? "Elevated: a timing or fee-payer correlation"
         : "High: a direct link is public";
}

function burnLeaks(c) {
    var out = [];
    if (c.kind === "private")
        out.push({ level: 0, text: "Burn from a private account: the holder stays private." });
    else
        out.push({ level: 2, text: "Burn from a public account: the holder, its balance and the burn are public on LEZ." });
    if (c.freshRecipient)
        out.push({ level: 0, text: "Fresh recipient address: nothing on Ethereum ties the release to your depositor address" +
                                   (c.relayer ? "." : ", as long as the account that sends it is not funded from your depositor address (or an account linked to it).") });
    else
        out.push({ level: 1, text: "The recipient is an address you used before: the release is linked to it." });
    if (c.relayer)
        out.push({ level: 0, text: "Released through a relayer: the recipient needs no ETH for gas." });
    else
        out.push({ level: 1, text: "You send the release yourself: your gas payer is linked to the recipient." });
    // The burn's LEZ fee (a private burn): from what a claim's gas drop left, by default (`lezFeeDrop`), else your own.
    if (c.kind === "private" && c.lezFeeDrop !== undefined)
        out.push(c.lezFeeDrop ? { level: 0, text: "Burn's LEZ fee: from what a claim's gas drop left in its one-time account; nothing is asked of any relayer, and on the zone the burn shows no link to that account or that claim." }
                              : { level: 1, text: OWN_BURN_FEE });
    if (c.delay === undefined || c.delay)
        out.push({ level: 0, text: "Delayed release: held for " + (c.delayHours || "a random number of") + " h after the burn, so the release's time does not point at your burn." });
    else
        out.push({ level: 1, text: "No delay: a release right after a burn narrows the burns it could be to those made just before." });
    return out;
}

function claimLeaks(c) {
    var out = [];
    if (c.mode === "private")
        out.push({ level: 0, text: "Private claim: proven without saying which deposit it spends (no leaf index, no depositor)." });
    else
        out.push({ level: 2, text: "Plaintext claim: names on LEZ which deposit paid which account." });
    if (c.kind === "public")
        out.push({ level: 2, text: "Public destination: the account and its new balance are public." });
    else if (c.kind === "private")
        out.push({ level: 0, text: "Private destination: the account and its balance stay private." });
    if (c.held && c.skipDelay)
        out.push({ level: 1, text: "Claiming before your random delay ends: the claim's time narrows which deposits it could be." });
    else if (c.held)
        out.push({ level: 0, text: "Held by your random delay: the claim will not follow the deposit closely in time." });
    if (c.relayer && c.mode === "private")
        out.push({ level: 0, text: GAS_DROP });
    else
        out.push({ level: 1, text: OWN_FEE });
    return out;
}
