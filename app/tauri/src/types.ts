// Shapes shared by the store, writer, connection and views (data-model.md).
export interface Crossover {
  freq_hz: number;
  slope_db_oct: number;
  type: "lr" | "bessel" | "butterworth";
}

export interface EqBand {
  band: number; // 1..31
  freq_hz: number;
  gain_db: number;
  q: number;
}

/** Reply of `channel.read` (engine ChannelState). */
export interface ChannelState {
  ch: number;
  gain_db: number;
  delay_ms: number;
  muted: boolean;
  phase_inverted: boolean;
  speaker_type: number; // 1..6 = HF, MF, LF, MHF, MLF, FF
  hpf: Crossover;
  lpf: Crossover;
  eq: EqBand[];
  eq_bypass: boolean | null;
}

export interface ChannelView extends Omit<ChannelState, "eq_bypass"> {
  eq_bypass: boolean;
}

export interface MasterState {
  volume_db: number;
  preset_slot?: number | null;
  noise_gate_db?: number;
  firmware?: string;
}

export type Connection = "disconnected" | "connecting" | "connected";
export type LowSource = "high_level" | "low_level" | "optical" | "usb_audio";
export type HighSource = "bluetooth" | "usb_disk";
export type DelayUnit = "ms" | "cm" | "inch";
export const SPEAKER_NAMES = ["hf", "mf", "lf", "mhf", "mlf", "ff"] as const;
export type SpeakerName = (typeof SPEAKER_NAMES)[number];

export interface MixerState {
  connection: Connection;
  user_disconnected: boolean;
  device_index: number;
  device_count: number;
  master: { volume_db: number; muted: boolean; low_source: LowSource; high_source: HighSource };
  delay_unit: DelayUnit;
  channels: ChannelView[]; // index 0 = CH1
  groups: number[][];
  solo: number | null;
  selected_ch: number;
  selected_band: number;
  overlay: number[]; // sorted channel numbers whose curve is also shown
  selected_marker: number | null;
  status_text: string;
  firmware: string | null;
}
