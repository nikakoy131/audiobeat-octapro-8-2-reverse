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
    #[serde(default)]
    pub ble: Option<BleInfo>,
    #[serde(default)]
    pub link_sim: Option<String>,
}

/// `engine.hello.ble`: whether the Bluetooth backend can be imported (never touches an adapter).
#[derive(Debug, Clone, Deserialize, Serialize, PartialEq)]
pub struct BleInfo {
    pub available: bool,
    pub backend: Option<String>,
    pub error: Option<String>,
}

/// One RTT class of `link.stats` (`op` or `block`); numbers are null before the first sample.
#[derive(Debug, Clone, Default, Deserialize, Serialize, PartialEq)]
pub struct RttClass {
    pub last_ms: Option<f64>,
    pub ewma_ms: Option<f64>,
    pub p95_ms: Option<f64>,
    pub max_ms: Option<f64>,
    #[serde(default)]
    pub samples: u64,
}

/// The latest disconnect of `link.stats.conn` (feature 007 FR-029).
#[derive(Debug, Clone, Deserialize, Serialize, PartialEq)]
pub struct LastDisconnect {
    pub cause: String,
    pub uptime_s: f64,
    pub rtt_ms: Option<f64>,
    pub reconnect_s: Option<f64>,
}

/// Outage counters of `link.stats.conn` (user disconnects are not counted).
#[derive(Debug, Clone, Default, Deserialize, Serialize, PartialEq)]
pub struct ConnStats {
    #[serde(default)]
    pub disconnects: u64,
    #[serde(default)]
    pub reconnects: u64,
    pub avg_reconnect_s: Option<f64>,
    pub longest_outage_s: Option<f64>,
    pub uptime_s: Option<f64>,
    pub last: Option<LastDisconnect>,
}

/// `link.stats` result and `event.link` params (contracts/engine-api.md).
#[derive(Debug, Clone, Deserialize, Serialize, PartialEq)]
pub struct LinkStats {
    pub transport: Option<String>,
    pub level: String,
    pub level_class: Option<String>,
    pub rtt_ms: Option<f64>,
    #[serde(default)]
    pub op: RttClass,
    #[serde(default)]
    pub block: RttClass,
    pub in_flight_ms: Option<f64>,
    #[serde(default)]
    pub queue_depth: u64,
    pub timeout_ms: Option<f64>,
    pub heartbeat_interval_ms: Option<f64>,
    #[serde(default)]
    pub timeouts_total: u64,
    #[serde(default)]
    pub stale_frames: u64,
    #[serde(default)]
    pub reconnects: u64,
    pub mtu: Option<u64>,
    #[serde(default)]
    pub mtu_low: bool,
    #[serde(default)]
    pub simulated: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub conn: Option<ConnStats>,
}

#[derive(Debug, Clone, Deserialize, Serialize, PartialEq)]
pub struct Connected {
    pub state: String,
    pub transport: Option<String>,
    pub firmware: Option<String>,
    pub device_count: Option<u64>,
    #[serde(default)]
    pub address: Option<String>,
    #[serde(default)]
    pub mtu: Option<u64>,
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
