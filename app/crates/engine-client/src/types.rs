//! Serde shapes of contracts/engine-api.md and data-model.md.

use serde::{Deserialize, Serialize};
use serde_json::Value;

#[derive(Debug, Clone, Deserialize, Serialize, PartialEq)]
pub struct Hello {
    pub api_version: u64,
    pub engine_version: String,
    pub methods: Vec<String>,
    pub transports: Vec<String>,
    pub platform: String,
}

#[derive(Debug, Clone, Deserialize, Serialize, PartialEq)]
pub struct Connected {
    pub state: String,
    pub transport: Option<String>,
    pub firmware: Option<String>,
    pub device_count: Option<u64>,
}

#[derive(Debug, Clone, Deserialize, Serialize, PartialEq)]
pub struct EqBand {
    pub band: u8,
    pub freq_hz: f64,
    pub gain_db: f64,
    pub q: f64,
}

/// Slope / type may be `"unknown:<hex>"` strings for unrecognised bytes, so they stay `Value`.
#[derive(Debug, Clone, Deserialize, Serialize, PartialEq)]
pub struct Crossover {
    pub freq_hz: f64,
    pub slope_db_oct: Value,
    #[serde(rename = "type")]
    pub kind: Value,
}

#[derive(Debug, Clone, Deserialize, Serialize, PartialEq)]
pub struct ChannelState {
    pub ch: u8,
    pub gain_db: f64,
    pub delay_ms: f64,
    pub muted: bool,
    pub phase_inverted: bool,
    pub speaker_type: u8,
    pub hpf: Crossover,
    pub lpf: Crossover,
    pub eq: Vec<EqBand>,
    pub eq_bypass: Option<bool>,
}

#[derive(Debug, Clone, Deserialize, Serialize, PartialEq)]
pub struct MasterState {
    pub volume_db: f64,
    pub preset_slot: Option<u8>,
    pub noise_gate_db: f64,
    pub firmware: String,
}

#[derive(Debug, Clone, Deserialize, Serialize, PartialEq)]
pub struct WriteResult {
    pub sent: bool,
    pub applied: Value,
    pub packet_hex: String,
}

#[derive(Debug, Clone, Deserialize, Serialize, PartialEq)]
pub struct ConnectionEvent {
    pub state: String,
    pub transport: Option<String>,
    pub reason: Option<String>,
}

#[derive(Debug, Clone, Deserialize, Serialize, PartialEq)]
pub struct KnobEvent {
    pub volume_db: f64,
    pub knob_step: u8,
    pub knob_exact: bool,
    pub source: u8,
    pub source_name: String,
}

#[derive(Debug, Clone, Deserialize, Serialize, PartialEq)]
pub struct LogEvent {
    pub level: String,
    pub message: String,
}
