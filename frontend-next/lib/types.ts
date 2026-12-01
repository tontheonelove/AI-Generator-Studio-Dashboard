export interface Lora {
  label: string;
  filename: string;
  strength: number;
}

export interface LoadingState {
  title: string;
  detail: string;
  progress?: number;
}

export type ResultState =
  | { kind: 'image'; url: string; seed: string | number; filename: string }
  | { kind: 'video'; url: string; seed: string | number; filename: string }
  | { kind: 'audio'; url: string; filename: string }
  | { kind: 'text'; text: string };

export interface TabProps {
  onLoading: (state: LoadingState | null) => void;
  onResult: (result: ResultState | null) => void;
}
export interface ComfyProfile {
  id: string;
  name: string;
  mode: 'local' | 'runpod';
  host?: string;
  port?: number;
  input_dir?: string;
  url?: string;
  api_key?: string;
}

export interface ComfySettings {
  active_id: string;
  profiles: ComfyProfile[];
  active?: { id: string; name: string; mode: string; http: string };
}

export interface ConnectionTestResult {
  ok: boolean;
  message: string;
  name?: string;
  mode?: string;
  device?: string;
  vram_total?: number;
}