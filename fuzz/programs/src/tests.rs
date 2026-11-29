use super::{actor, names, program};
use ferrata_lez_bridge_wire::{fees_actor, BridgeMessage, VaultProof};

#[test]
fn fee_messages_name_the_configuration_token_and_fees_actor() {
    let config_id = [0x11; 32];
    let token = [0x22; 20];
    let messages = [
        BridgeMessage::CollectFees { config_id, token, record_slot: 9, limit: 100, proof: VaultProof::default() },
        BridgeMessage::AccrueFees { config_id, token, total: [0; 32], limit: 100 },
        BridgeMessage::MintFees { config_id, token, amount: 100 },
    ];

    for message in &messages {
        let n = names(message);
        assert_eq!(n.config_id, config_id);
        assert_eq!(n.token, token);
        assert_eq!(actor(8, &n), fees_actor(program(), &config_id, &token));
    }
}
