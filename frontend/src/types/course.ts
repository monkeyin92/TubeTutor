export type CourseStatus =
  | 'queued'
  | 'extracting'
  | 'downloading'
  | 'capturing_frames'
  | 'chunking'
  | 'generating'
  | 'summarizing'
  | 'paused_image_config'
  | 'completed'
  | 'failed';

export type ModuleStatus = 'pending' | 'generating' | 'auditing' | 'completed' | 'failed';
export type AuditStatus = 'pending' | 'passed' | 'supplemented' | 'skipped' | 'failed';

export interface ChapterInfo {
  title: string;
  start_time: number;
  end_time: number;
}

export interface TranscriptSegment {
  start: number;
  end: number;
  text: string;
  zh?: string | null;
}

export interface FrameInfo {
  id?: number | null;
  filename: string;
  timestamp: number;
  phash: string;
  scene_score: number;
  width: number;
  height: number;
}

export interface KeyConcept {
  term: string;
  english_term: string;
  definition: string;
  timestamp?: string | null;
}

export interface QuizItem {
  type: 'mcq' | 'short_answer';
  question: string;
  options: string[];
  answer: string;
  explanation: string;
}

export interface AuditOmission {
  category: string;
  timestamp: string;
  target_heading: string;
  description: string;
  supplement_markdown: string;
}

export interface GlossaryEntry {
  term: string;
  english_term: string;
  definition: string;
  module_ids: number[];
}

export interface ModuleDetail {
  id: number;
  course_id: string;
  module_index: number;
  chapter_title: string;
  title: string;
  start_sec: number;
  end_sec: number;
  status: ModuleStatus;
  audit_status: AuditStatus;
  audit_summary: string;
  audit_omissions_count: number;
  audit_omissions: AuditOmission[];
  is_completed: boolean;
  frame_count: number;
  error_message?: string | null;
  segments: TranscriptSegment[];
  zh_translated: boolean;
  bound_frames: FrameInfo[];
  pass1_markdown: string;
  lecture_markdown: string;
  tldr_hook?: string;
  learning_objectives?: string[];
  estimated_minutes?: number;
  illustrations?: Array<{
    filename: string;
    url: string;
    title: string;
    caption: string;
    insert_after_heading?: string;
  }>;
  practice_labs?: PracticeLab[];
  key_concepts: KeyConcept[];
  quizzes: QuizItem[];
  updated_at: string;
}

export interface CourseSummary {
  id: string;
  youtube_url: string;
  youtube_id: string;
  title: string;
  channel: string;
  thumbnail_url: string;
  duration_sec: number;
  status: CourseStatus;
  stage_message: string;
  progress_percent: number;
  total_modules: number;
  completed_modules: number;
  learned_modules: number;
  subtitle_source: string;
  has_zh_subtitles: boolean;
  auto_cleanup_video: boolean;
  raw_video_exists: boolean;
  raw_video_size_bytes: number;
  error_message?: string | null;
  playlist_id?: string | null;
  playlist_index?: number;
  created_at: string;
  updated_at: string;
}

export interface KnowledgeMapNode {
  title: string;
  summary: string;
  module_index: number;
}

export interface KnowledgeMap {
  title?: string;
  groups?: Array<{
    name: string;
    nodes: KnowledgeMapNode[];
  }>;
}

export interface CourseDetail extends CourseSummary {
  chapters: ChapterInfo[];
  overview_markdown: string;
  knowledge_map?: KnowledgeMap;
  glossary: GlossaryEntry[];
  modules: ModuleDetail[];
  frames_count: number;
  playlist_title?: string | null;
  playlist_total?: number;
  prev_course_id?: string | null;
  next_course_id?: string | null;
}

export interface TutorMessage {
  id: number;
  course_id: string;
  module_id: number;
  role: 'user' | 'assistant';
  content: string;
  quoted_text?: string | null;
  included_images: boolean;
  created_at: string;
}

export interface QuizAttempt {
  id: number;
  course_id: string;
  module_id: number;
  quiz_index: number;
  user_answer: string;
  is_correct?: boolean | null;
  score?: number | null;
  ai_feedback: string;
  updated_at: string;
}

export interface ToolCheck {
  name: string;
  available: boolean;
  path?: string | null;
  version?: string | null;
}

export interface DependencyCheck {
  id: string;
  name: string;
  available: boolean;
  required: boolean;
  path?: string | null;
  version?: string | null;
  purpose: string;
  install_cmd: string;
  install_note: string;
}

export interface HealthIssue {
  severity: 'error' | 'warn';
  code: string;
  title: string;
  detail: string;
  install_cmd: string;
  action_url: string;
  action_label: string;
}

export interface HealthStatus {
  ok: boolean;
  health_level: 'ok' | 'warn' | 'error';
  ffmpeg: ToolCheck;
  ffprobe: ToolCheck;
  ytdlp: ToolCheck;
  codex: ToolCheck;
  agy: ToolCheck;
  claude: ToolCheck;
  mlx_tts: ToolCheck;
  mlx_stt: ToolCheck;
  llm_provider: string;
  llm_provider_label: string;
  llm_configured: boolean;
  llm_base_url: string;
  llm_model: string;
  llm_audit_provider: string;
  llm_audit_provider_label: string;
  llm_audit_configured: boolean;
  llm_audit_model: string;
  llm_tutor_provider: string;
  llm_tutor_provider_label: string;
  llm_tutor_configured: boolean;
  llm_tutor_model: string;
  image_provider: string;
  image_provider_label: string;
  image_configured: boolean;
  image_enabled: boolean;
  image_required: boolean;
  image_model: string;
  tts_provider: string;
  tts_provider_label: string;
  tts_configured: boolean;
  tts_model: string;
  stt_provider: string;
  stt_provider_label: string;
  stt_configured: boolean;
  stt_model: string;
  proxy_configured: boolean;
  cookies_browser: string;
  max_concurrent_modules: number;
  data_dir: string;
  os_name: string;
  dependencies: DependencyCheck[];
  issues: HealthIssue[];
}

export interface LLMTestResult {
  ok: boolean;
  provider: string;
  model: string;
  latency_ms: number;
  reply: string;
  error?: string | null;
}

export interface AudioSegmentInfo {
  index: number;
  heading: string;
  text: string;
  filename: string;
  url: string;
  duration_sec: number;
}

export interface ModuleAudioManifest {
  module_id: number;
  ready: boolean;
  tts_configured: boolean;
  tts_provider: string;
  model: string;
  voice: string;
  full_audio_url?: string | null;
  total_duration_sec: number;
  segments: AudioSegmentInfo[];
  generated_at?: string | null;
}

export interface SnapshotEvent {
  type: 'snapshot';
  course: CourseSummary;
  modules: Array<{
    id: number;
    module_index: number;
    title: string;
    status: ModuleStatus;
    audit_status: AuditStatus;
    audit_summary: string;
    audit_omissions_count: number;
    error_message?: string | null;
  }>;
}

// ---------------- Settings Center & Auto-Discovery ----------------

export type ModelCategory = 'llm' | 'tts' | 'image' | 'stt';

export interface DiscoveredModel {
  id: string;
  label: string;
  category: ModelCategory;
  efforts: string[];
  voices: string[];
  languages: string[];
  modalities: string[];
}

export interface ApiConnection {
  id: string;
  name: string;
  kind: 'openai_compatible';
  base_url: string;
  api_key?: string;
  api_key_masked?: string;
  has_api_key?: boolean;
  enabled: boolean;
  models: DiscoveredModel[];
  last_tested_at?: string | null;
  last_latency_ms?: number | null;
}

export interface SlotBinding {
  source: string;
  model: string;
  reasoning_effort: string;
  enabled: boolean;
  voice: string;
  lang_code: string;
  speed: number;
  instruct: string;
  size: string;
  language: string;
}

export interface RuntimeSettings {
  revision?: number;
  api_connections: ApiConnection[];
  slots: Record<string, SlotBinding>;
  network: {
    ytdlp_proxy: string;
    ytdlp_cookies_from_browser: string;
    max_concurrent_modules: number;
    llm_timeout_sec: number;
  };
  local_cli: {
    codex_bin: string;
    codex_extra_args: string;
    agy_bin: string;
    agy_extra_args: string;
    claude_bin: string;
    claude_extra_args: string;
    mlx_tts_bin: string;
    mlx_stt_bin: string;
  };
  pedagogy: {
    generate_illustrations: boolean;
  };
}

export interface LocalProviderStatus {
  id: string;
  name: string;
  kind: 'cli' | 'local_tts' | 'local_stt' | 'local_http';
  available: boolean;
  status: 'ready' | 'offline' | 'missing';
  path?: string | null;
  base_url?: string | null;
  version?: string | null;
  detail: string;
  models: DiscoveredModel[];
  server_running: boolean;
}

export interface LocalDiscoveryResponse {
  providers: LocalProviderStatus[];
  tools: ToolCheck[];
}

export interface ConnectionTestResponse {
  ok: boolean;
  latency_ms: number;
  models: DiscoveredModel[];
  message: string;
  error?: string | null;
}

export interface SlotTestResponse {
  ok: boolean;
  slot: string;
  latency_ms: number;
  reply: string;
  audio_base64?: string | null;
  audio_mime?: string | null;
  duration_sec?: number | null;
  image_base64?: string | null;
  image_mime?: string | null;
  error?: string | null;
}

// ---------------- 3-Mode Active Coding Practice Labs ----------------

export type PracticeMode = 'fill_core' | 'bug_hunt' | 'arch_critique';

export interface HiddenBug {
  symptom: string;
  root_cause: string;
  fix_explanation: string;
}

export interface PracticeLab {
  mode: PracticeMode;
  title: string;
  language: string;
  scenario: string;
  why_hand_code: string;
  scaffold_code: string;
  test_code: string;
  solution_code: string;
  hints: string[];
  hidden_bugs: HiddenBug[];
  design_prompt: string;
  critique_questions: string[];
  twist_challenge: string;
}

export interface PracticeRunResult {
  executed: boolean;
  passed: boolean;
  exit_code: number;
  stdout: string;
  stderr: string;
  message: string;
}

export interface PracticeSubmission {
  id: number;
  course_id: string;
  module_id: number;
  lab_index: number;
  mode: PracticeMode;
  user_code: string;
  user_notes: string;
  passed?: boolean | null;
  score?: number | null;
  test_output: string;
  ai_feedback: string;
  updated_at: string;
}

// ---------------- YouTube Playlists ----------------

export type PlaylistStatus =
  | 'generating'
  | 'completed'
  | 'paused_image_config'
  | 'partial_failed'
  | 'failed';

export interface PlaylistVideoItem {
  index: number;
  youtube_id: string;
  youtube_url: string;
  title: string;
  channel: string;
  duration_sec: number;
  thumbnail_url: string;
  already_imported: boolean;
}

export interface PlaylistPreviewResponse {
  youtube_playlist_id: string;
  youtube_url: string;
  title: string;
  channel: string;
  thumbnail_url: string;
  description: string;
  total_count: number;
  skipped_unavailable: number;
  videos: PlaylistVideoItem[];
}

export interface PlaylistCreatePayload {
  youtube_url: string;
  auto_cleanup_video: boolean;
  title?: string;
  channel?: string;
  thumbnail_url?: string;
  description?: string;
  videos?: Array<{
    youtube_id: string;
    title: string;
    channel?: string;
    duration_sec?: number;
    thumbnail_url?: string;
  }>;
}

export interface PlaylistSummary {
  id: string;
  youtube_url: string;
  youtube_playlist_id: string;
  title: string;
  channel: string;
  thumbnail_url: string;
  description: string;
  auto_cleanup_video: boolean;
  status: PlaylistStatus;
  total_videos: number;
  completed_videos: number;
  active_videos: number;
  paused_videos: number;
  failed_videos: number;
  queued_videos: number;
  total_modules: number;
  learned_modules: number;
  total_duration_sec: number;
  progress_percent: number;
  created_at: string;
  updated_at: string;
}

export interface PlaylistDetail extends PlaylistSummary {
  courses: CourseSummary[];
}
