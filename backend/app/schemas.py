"""Pydantic schemas for TubeTutor API and pipeline models."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


CourseStatus = Literal[
    "queued",
    "extracting",
    "downloading",
    "capturing_frames",
    "chunking",
    "generating",
    "summarizing",
    "paused_image_config",
    "completed",
    "failed",
]

ModuleStatus = Literal["pending", "generating", "auditing", "completed", "failed"]

AuditStatus = Literal["pending", "passed", "supplemented", "skipped", "failed"]


class ChapterInfo(BaseModel):
    title: str
    start_time: float
    end_time: float


class TranscriptSegment(BaseModel):
    start: float
    end: float
    text: str
    zh: str | None = None


class FrameInfo(BaseModel):
    id: int | None = None
    filename: str
    timestamp: float
    phash: str
    scene_score: float = 0.0
    width: int = 0
    height: int = 0


class KeyConcept(BaseModel):
    term: str
    english_term: str = ""
    definition: str
    timestamp: str | None = None


class QuizItem(BaseModel):
    type: Literal["mcq", "short_answer"] = "mcq"
    question: str
    options: list[str] = Field(default_factory=list)
    answer: str
    explanation: str = ""


class AuditOmission(BaseModel):
    category: str = "遗漏要点"
    timestamp: str = ""
    target_heading: str = ""
    description: str = ""
    supplement_markdown: str = ""


class GlossaryEntry(BaseModel):
    term: str
    english_term: str = ""
    definition: str
    module_ids: list[int] = Field(default_factory=list)


class CourseCreateRequest(BaseModel):
    youtube_url: str
    auto_cleanup_video: bool = False


class ProgressUpdateRequest(BaseModel):
    is_completed: bool


class TutorRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=8000)
    quoted_text: str | None = Field(default=None, max_length=4000)
    include_images: bool = True


class QuizSubmitRequest(BaseModel):
    user_answer: str = Field(..., min_length=1, max_length=4000)


class TutorMessageOut(BaseModel):
    id: int
    course_id: str
    module_id: int
    role: Literal["user", "assistant"]
    content: str
    quoted_text: str | None = None
    included_images: bool = False
    created_at: str


class QuizAttemptOut(BaseModel):
    id: int
    course_id: str
    module_id: int
    quiz_index: int
    user_answer: str
    is_correct: bool | None = None
    score: int | None = None
    ai_feedback: str = ""
    updated_at: str


class ModuleSummary(BaseModel):
    id: int
    course_id: str
    module_index: int
    chapter_title: str = ""
    title: str
    start_sec: float
    end_sec: float
    status: ModuleStatus
    audit_status: AuditStatus
    audit_summary: str = ""
    audit_omissions_count: int = 0
    is_completed: bool = False
    frame_count: int = 0
    error_message: str | None = None


class ModuleDetail(ModuleSummary):
    segments: list[TranscriptSegment] = Field(default_factory=list)
    zh_translated: bool = False
    bound_frames: list[FrameInfo] = Field(default_factory=list)
    pass1_markdown: str = ""
    lecture_markdown: str = ""
    tldr_hook: str = ""
    learning_objectives: list[str] = Field(default_factory=list)
    estimated_minutes: int = 5
    illustrations: list[dict[str, Any]] = Field(default_factory=list)
    practice_labs: list[PracticeLab] = Field(default_factory=list)
    audit_omissions: list[AuditOmission] = Field(default_factory=list)
    key_concepts: list[KeyConcept] = Field(default_factory=list)
    quizzes: list[QuizItem] = Field(default_factory=list)
    updated_at: str


class CourseSummary(BaseModel):
    id: str
    youtube_url: str
    youtube_id: str
    title: str
    channel: str = ""
    thumbnail_url: str = ""
    duration_sec: float = 0.0
    status: CourseStatus
    stage_message: str = ""
    progress_percent: float = 0.0
    total_modules: int = 0
    completed_modules: int = 0
    learned_modules: int = 0
    subtitle_source: str = ""
    has_zh_subtitles: bool = False
    auto_cleanup_video: bool = False
    raw_video_exists: bool = False
    raw_video_size_bytes: int = 0
    error_message: str | None = None
    playlist_id: str | None = None
    playlist_index: int = 0
    created_at: str
    updated_at: str


class CourseDetail(CourseSummary):
    chapters: list[ChapterInfo] = Field(default_factory=list)
    overview_markdown: str = ""
    knowledge_map: dict[str, Any] = Field(default_factory=dict)
    glossary: list[GlossaryEntry] = Field(default_factory=list)
    modules: list[ModuleDetail] = Field(default_factory=list)
    frames_count: int = 0
    playlist_title: str | None = None
    playlist_total: int = 0
    prev_course_id: str | None = None
    next_course_id: str | None = None


PlaylistStatus = Literal[
    "generating",
    "completed",
    "paused_image_config",
    "partial_failed",
    "failed",
]


class PlaylistPreviewRequest(BaseModel):
    youtube_url: str


class PlaylistVideoItem(BaseModel):
    index: int
    youtube_id: str
    youtube_url: str
    title: str
    channel: str = ""
    duration_sec: float = 0.0
    thumbnail_url: str = ""
    already_imported: bool = False


class PlaylistPreviewResponse(BaseModel):
    youtube_playlist_id: str
    youtube_url: str
    title: str
    channel: str = ""
    thumbnail_url: str = ""
    description: str = ""
    total_count: int
    skipped_unavailable: int = 0
    videos: list[PlaylistVideoItem] = Field(default_factory=list)


class PlaylistVideoCreateItem(BaseModel):
    youtube_id: str
    title: str = ""
    channel: str = ""
    duration_sec: float = 0.0
    thumbnail_url: str = ""


class PlaylistCreateRequest(BaseModel):
    youtube_url: str
    auto_cleanup_video: bool = False
    title: str | None = None
    channel: str = ""
    thumbnail_url: str = ""
    description: str = ""
    videos: list[PlaylistVideoCreateItem] | None = None


class PlaylistSummary(BaseModel):
    id: str
    youtube_url: str
    youtube_playlist_id: str
    title: str
    channel: str = ""
    thumbnail_url: str = ""
    description: str = ""
    auto_cleanup_video: bool = False
    status: PlaylistStatus
    total_videos: int = 0
    completed_videos: int = 0
    active_videos: int = 0
    paused_videos: int = 0
    failed_videos: int = 0
    queued_videos: int = 0
    total_modules: int = 0
    learned_modules: int = 0
    total_duration_sec: float = 0.0
    progress_percent: float = 0.0
    created_at: str
    updated_at: str


class PlaylistDetail(PlaylistSummary):
    courses: list[CourseSummary] = Field(default_factory=list)


class ToolCheck(BaseModel):
    name: str
    available: bool
    path: str | None = None
    version: str | None = None


class DependencyCheck(BaseModel):
    id: str
    name: str
    available: bool
    required: bool = False
    path: str | None = None
    version: str | None = None
    purpose: str = ""
    install_cmd: str = ""
    install_note: str = ""


class HealthIssue(BaseModel):
    severity: Literal["error", "warn"]
    code: str
    title: str
    detail: str
    install_cmd: str = ""
    action_url: str = ""
    action_label: str = ""


class HealthStatus(BaseModel):
    ok: bool
    health_level: Literal["ok", "warn", "error"] = "ok"
    ffmpeg: ToolCheck
    ffprobe: ToolCheck
    ytdlp: ToolCheck
    codex: ToolCheck
    agy: ToolCheck
    claude: ToolCheck
    mlx_tts: ToolCheck
    mlx_stt: ToolCheck
    llm_provider: str
    llm_provider_label: str = ""
    llm_configured: bool
    llm_base_url: str
    llm_model: str
    llm_audit_provider: str
    llm_audit_provider_label: str = ""
    llm_audit_configured: bool = True
    llm_audit_model: str
    llm_tutor_provider: str
    llm_tutor_provider_label: str = ""
    llm_tutor_configured: bool = True
    llm_tutor_model: str
    image_provider: str = "disabled"
    image_provider_label: str = "未配置"
    image_configured: bool = False
    image_enabled: bool = False
    image_required: bool = True
    image_model: str = ""
    tts_provider: str
    tts_provider_label: str = ""
    tts_configured: bool
    tts_model: str
    stt_provider: str
    stt_provider_label: str = ""
    stt_configured: bool
    stt_model: str
    proxy_configured: bool
    cookies_browser: str
    max_concurrent_modules: int
    data_dir: str
    os_name: str = ""
    dependencies: list[DependencyCheck] = Field(default_factory=list)
    issues: list[HealthIssue] = Field(default_factory=list)


class LLMTestResult(BaseModel):
    ok: bool
    provider: str = "openai"
    model: str
    latency_ms: int
    reply: str = ""
    error: str | None = None


class AudioSegmentInfo(BaseModel):
    index: int
    heading: str
    text: str
    filename: str
    url: str
    duration_sec: float


class ModuleAudioManifest(BaseModel):
    module_id: int
    ready: bool
    tts_configured: bool
    tts_provider: str
    model: str = ""
    voice: str = ""
    full_audio_url: str | None = None
    total_duration_sec: float = 0.0
    segments: list[AudioSegmentInfo] = Field(default_factory=list)
    generated_at: str | None = None


# ---------------- Settings Center & Discovery Schemas ----------------

ModelCategory = Literal["llm", "tts", "image", "stt"]


class DiscoveredModel(BaseModel):
    id: str
    label: str = ""
    category: ModelCategory = "llm"
    efforts: list[str] = Field(default_factory=list)
    voices: list[str] = Field(default_factory=list)
    languages: list[str] = Field(default_factory=list)
    modalities: list[str] = Field(default_factory=list)


class ApiConnectionOut(BaseModel):
    id: str
    name: str
    kind: Literal["openai_compatible"] = "openai_compatible"
    base_url: str
    api_key_masked: str = ""
    has_api_key: bool = False
    enabled: bool = True
    models: list[DiscoveredModel] = Field(default_factory=list)
    last_tested_at: str | None = None
    last_latency_ms: int | None = None


class ApiConnectionIn(BaseModel):
    id: str
    name: str
    kind: Literal["openai_compatible"] = "openai_compatible"
    base_url: str
    api_key: str = ""
    enabled: bool = True
    models: list[DiscoveredModel] = Field(default_factory=list)
    last_tested_at: str | None = None
    last_latency_ms: int | None = None


class SlotBinding(BaseModel):
    source: str = ""
    model: str = ""
    reasoning_effort: str = ""
    enabled: bool = True
    voice: str = ""
    lang_code: str = "chinese"
    speed: float = 1.0
    instruct: str = ""
    size: str = "1024x1024"
    language: str = ""


class NetworkSettings(BaseModel):
    ytdlp_proxy: str = ""
    ytdlp_cookies_from_browser: str = ""
    max_concurrent_modules: int = 3
    llm_timeout_sec: int = 600


class LocalCliSettings(BaseModel):
    codex_bin: str = "codex"
    codex_extra_args: str = ""
    agy_bin: str = "agy"
    agy_extra_args: str = ""
    claude_bin: str = "claude"
    claude_extra_args: str = ""
    mlx_tts_bin: str = ""
    mlx_stt_bin: str = ""


class PedagogySettings(BaseModel):
    generate_illustrations: bool = True


# ---------------- 3-Mode Active Coding Practice Lab Schemas ----------------

PracticeMode = Literal["fill_core", "bug_hunt", "arch_critique"]


class HiddenBug(BaseModel):
    symptom: str = ""
    root_cause: str = ""
    fix_explanation: str = ""


class PracticeLab(BaseModel):
    mode: PracticeMode
    title: str
    language: str = "python"
    scenario: str = ""
    why_hand_code: str = ""
    scaffold_code: str = ""
    test_code: str = ""
    solution_code: str = ""
    hints: list[str] = Field(default_factory=list)
    hidden_bugs: list[HiddenBug] = Field(default_factory=list)
    design_prompt: str = ""
    critique_questions: list[str] = Field(default_factory=list)
    twist_challenge: str = ""


class PracticeRunRequest(BaseModel):
    code: str = Field(..., max_length=32000)


class PracticeRunResult(BaseModel):
    executed: bool
    passed: bool
    exit_code: int
    stdout: str = ""
    stderr: str = ""
    message: str = ""


class PracticeSubmitRequest(BaseModel):
    code: str = Field(default="", max_length=32000)
    notes: str = Field(default="", max_length=8000)
    mode: PracticeMode = "fill_core"


class PracticeSubmissionOut(BaseModel):
    id: int
    course_id: str
    module_id: int
    lab_index: int
    mode: str
    user_code: str
    user_notes: str
    passed: bool | None = None
    score: int | None = None
    test_output: str = ""
    ai_feedback: str = ""
    updated_at: str


class RuntimeSettingsOut(BaseModel):
    revision: int = 1
    api_connections: list[ApiConnectionOut] = Field(default_factory=list)
    slots: dict[str, SlotBinding] = Field(default_factory=dict)
    network: NetworkSettings = Field(default_factory=NetworkSettings)
    local_cli: LocalCliSettings = Field(default_factory=LocalCliSettings)
    pedagogy: PedagogySettings = Field(default_factory=PedagogySettings)


class RuntimeSettingsIn(BaseModel):
    api_connections: list[ApiConnectionIn] = Field(default_factory=list)
    slots: dict[str, SlotBinding] = Field(default_factory=dict)
    network: NetworkSettings = Field(default_factory=NetworkSettings)
    local_cli: LocalCliSettings = Field(default_factory=LocalCliSettings)
    pedagogy: PedagogySettings = Field(default_factory=PedagogySettings)


class LocalProviderStatus(BaseModel):
    id: str
    name: str
    kind: Literal["cli", "local_tts", "local_stt", "local_http"]
    available: bool
    status: Literal["ready", "offline", "missing"]
    path: str | None = None
    base_url: str | None = None
    version: str | None = None
    detail: str = ""
    models: list[DiscoveredModel] = Field(default_factory=list)
    server_running: bool = False


class LocalDiscoveryResponse(BaseModel):
    providers: list[LocalProviderStatus] = Field(default_factory=list)
    tools: list[ToolCheck] = Field(default_factory=list)


class ConnectionTestRequest(BaseModel):
    connection_id: str | None = None
    source: str | None = None
    base_url: str = ""
    api_key: str = ""


class ConnectionTestResponse(BaseModel):
    ok: bool
    latency_ms: int
    models: list[DiscoveredModel] = Field(default_factory=list)
    message: str = ""
    error: str | None = None


class SlotTestRequest(BaseModel):
    slot: Literal["lecture_llm", "audit_llm", "tutor_llm", "tts", "image", "stt"]
    binding: SlotBinding | None = None


class SlotTestResponse(BaseModel):
    ok: bool
    slot: str
    latency_ms: int
    reply: str = ""
    audio_base64: str | None = None
    audio_mime: str | None = None
    duration_sec: float | None = None
    image_base64: str | None = None
    image_mime: str | None = None
    error: str | None = None


def json_safe(value: Any) -> Any:
    """Helper for Pydantic model conversion inside dict payloads."""
    if isinstance(value, BaseModel):
        return value.model_dump()
    if isinstance(value, list):
        return [json_safe(item) for item in value]
    return value
