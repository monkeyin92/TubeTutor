import type {
  ConnectionTestResponse,
  CourseDetail,
  CourseSummary,
  HealthStatus,
  LLMTestResult,
  LocalDiscoveryResponse,
  ModuleAudioManifest,
  ModuleDetail,
  PlaylistCreatePayload,
  PlaylistDetail,
  PlaylistPreviewResponse,
  PlaylistSummary,
  PracticeMode,
  PracticeRunResult,
  PracticeSubmission,
  QuizAttempt,
  RuntimeSettings,
  SlotBinding,
  SlotTestResponse,
  SnapshotEvent,
  TutorMessage,
} from '../types/course';

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(url, {
    ...init,
    headers: {
      'Content-Type': 'application/json',
      ...(init?.headers || {}),
    },
  });
  if (!resp.ok) {
    let detail = `请求失败 (${resp.status})`;
    try {
      const data = await resp.json();
      if (data?.detail) detail = String(data.detail);
    } catch {
      // ignore non-json error body
    }
    throw new Error(detail);
  }
  return resp.json() as Promise<T>;
}

export const api = {
  getHealth: () => requestJson<HealthStatus>('/api/health'),
  testLLM: () => requestJson<LLMTestResult>('/api/health/test-llm', { method: 'POST' }),

  getSettings: () => requestJson<RuntimeSettings>('/api/settings'),
  saveSettings: (payload: RuntimeSettings) =>
    requestJson<RuntimeSettings>('/api/settings', {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  discoverProviders: () => requestJson<LocalDiscoveryResponse>('/api/settings/discover'),
  testConnection: (payload: {
    connection_id?: string;
    source?: string;
    base_url?: string;
    api_key?: string;
  }) =>
    requestJson<ConnectionTestResponse>('/api/settings/connections/test', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  testSlot: (slot: string, binding?: SlotBinding) =>
    requestJson<SlotTestResponse>('/api/settings/slots/test', {
      method: 'POST',
      body: JSON.stringify({ slot, binding }),
    }),

  listCourses: (scope: 'all' | 'single' | 'playlist' = 'all') =>
    requestJson<CourseSummary[]>(scope === 'all' ? '/api/courses' : `/api/courses?scope=${scope}`),
  createCourse: (youtube_url: string, auto_cleanup_video: boolean) =>
    requestJson<CourseSummary>('/api/courses', {
      method: 'POST',
      body: JSON.stringify({ youtube_url, auto_cleanup_video }),
    }),
  previewPlaylist: (youtube_url: string) =>
    requestJson<PlaylistPreviewResponse>('/api/playlists/preview', {
      method: 'POST',
      body: JSON.stringify({ youtube_url }),
    }),
  listPlaylists: () => requestJson<PlaylistSummary[]>('/api/playlists'),
  createPlaylist: (payload: PlaylistCreatePayload) =>
    requestJson<PlaylistDetail>('/api/playlists', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  getPlaylist: (playlistId: string) => requestJson<PlaylistDetail>(`/api/playlists/${playlistId}`),
  resumePlaylistAll: (playlistId: string) =>
    requestJson<PlaylistDetail>(`/api/playlists/${playlistId}/resume-all`, { method: 'POST' }),
  relecturePlaylistAll: (playlistId: string) =>
    requestJson<PlaylistDetail>(`/api/playlists/${playlistId}/relecture-all`, { method: 'POST' }),
  deletePlaylist: (playlistId: string) =>
    requestJson<{ deleted: boolean; deleted_courses: number }>(`/api/playlists/${playlistId}`, {
      method: 'DELETE',
    }),
  getCourse: (courseId: string) => requestJson<CourseDetail>(`/api/courses/${courseId}`),
  relectureCourse: (courseId: string) =>
    requestJson<CourseSummary>(`/api/courses/${courseId}/relecture`, { method: 'POST' }),
  deleteCourse: (courseId: string) =>
    requestJson<{ deleted: boolean }>(`/api/courses/${courseId}`, { method: 'DELETE' }),
  resumeCourse: (courseId: string) =>
    requestJson<CourseSummary>(`/api/courses/${courseId}/resume`, { method: 'POST' }),
  deleteRawVideo: (courseId: string) =>
    requestJson<{ deleted: boolean; freed_bytes: number }>(
      `/api/courses/${courseId}/raw-video`,
      { method: 'DELETE' }
    ),

  updateProgress: (courseId: string, moduleId: number, is_completed: boolean) =>
    requestJson<ModuleDetail>(`/api/courses/${courseId}/modules/${moduleId}/progress`, {
      method: 'PATCH',
      body: JSON.stringify({ is_completed }),
    }),
  regenerateModule: (courseId: string, moduleId: number) =>
    requestJson<ModuleDetail>(`/api/courses/${courseId}/modules/${moduleId}/regenerate`, {
      method: 'POST',
    }),
  translateSubtitles: (courseId: string, moduleId: number) =>
    requestJson<ModuleDetail>(
      `/api/courses/${courseId}/modules/${moduleId}/translate-subtitles`,
      { method: 'POST' }
    ),

  getModuleAudio: (courseId: string, moduleId: number) =>
    requestJson<ModuleAudioManifest>(`/api/courses/${courseId}/modules/${moduleId}/audio`),
  generateModuleAudio: (courseId: string, moduleId: number, force = false) =>
    requestJson<ModuleAudioManifest>(
      `/api/courses/${courseId}/modules/${moduleId}/audio/generate?force=${force ? 'true' : 'false'}`,
      { method: 'POST' }
    ),

  listTutorMessages: (courseId: string, moduleId: number) =>
    requestJson<TutorMessage[]>(`/api/courses/${courseId}/modules/${moduleId}/tutor`),
  clearTutorMessages: (courseId: string, moduleId: number) =>
    requestJson<{ deleted: number }>(`/api/courses/${courseId}/modules/${moduleId}/tutor`, {
      method: 'DELETE',
    }),

  listQuizAttempts: (courseId: string, moduleId: number) =>
    requestJson<QuizAttempt[]>(`/api/courses/${courseId}/modules/${moduleId}/quizzes/attempts`),
  submitQuiz: (courseId: string, moduleId: number, quizIndex: number, user_answer: string) =>
    requestJson<QuizAttempt>(
      `/api/courses/${courseId}/modules/${moduleId}/quizzes/${quizIndex}/submit`,
      {
        method: 'POST',
        body: JSON.stringify({ user_answer }),
      }
    ),

  listPracticeSubmissions: (courseId: string, moduleId: number) =>
    requestJson<PracticeSubmission[]>(
      `/api/courses/${courseId}/modules/${moduleId}/practice/submissions`
    ),
  generatePracticeLabs: (courseId: string, moduleId: number) =>
    requestJson<ModuleDetail>(
      `/api/courses/${courseId}/modules/${moduleId}/practice/generate`,
      { method: 'POST' }
    ),
  runPracticeTests: (courseId: string, moduleId: number, labIndex: number, code: string) =>
    requestJson<PracticeRunResult>(
      `/api/courses/${courseId}/modules/${moduleId}/practice/${labIndex}/run`,
      {
        method: 'POST',
        body: JSON.stringify({ code }),
      }
    ),
  submitPractice: (
    courseId: string,
    moduleId: number,
    labIndex: number,
    payload: { code: string; notes: string; mode: PracticeMode }
  ) =>
    requestJson<PracticeSubmission>(
      `/api/courses/${courseId}/modules/${moduleId}/practice/${labIndex}/submit`,
      {
        method: 'POST',
        body: JSON.stringify(payload),
      }
    ),

  frameUrl: (courseId: string, filename: string) =>
    `/api/courses/${courseId}/frames/${encodeURIComponent(filename)}`,
  videoUrl: (courseId: string) => `/api/courses/${courseId}/video`,
  exportUrl: (courseId: string) => `/api/courses/${courseId}/export`,
};

export function subscribeCourseEvents(
  courseId: string,
  onSnapshot: (snap: SnapshotEvent) => void,
  onError?: () => void
): () => void {
  const es = new EventSource(`/api/courses/${courseId}/events`);
  es.addEventListener('snapshot', (ev) => {
    try {
      const data = JSON.parse((ev as MessageEvent).data) as SnapshotEvent;
      onSnapshot(data);
    } catch {
      // ignore malformed event
    }
  });
  es.onerror = () => {
    onError?.();
  };
  return () => es.close();
}

export async function streamTutorChat(
  courseId: string,
  moduleId: number,
  payload: { message: string; quoted_text?: string | null; include_images: boolean },
  handlers: {
    onUserMessage: (msg: TutorMessage) => void;
    onToken: (delta: string) => void;
    onDone: (msg: TutorMessage) => void;
    onError: (errMsg: string) => void;
  },
  signal?: AbortSignal
): Promise<void> {
  const resp = await fetch(`/api/courses/${courseId}/modules/${moduleId}/tutor/stream`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
    signal,
  });
  if (!resp.ok || !resp.body) {
    let msg = `请求失败 (${resp.status})`;
    try {
      const j = await resp.json();
      if (j?.detail) msg = String(j.detail);
    } catch {
      // ignore
    }
    handlers.onError(msg);
    return;
  }

  const reader = resp.body.getReader();
  const decoder = new TextDecoder('utf-8');
  let buffer = '';

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const frames = buffer.split('\n\n');
    buffer = frames.pop() ?? '';

    for (const frame of frames) {
      if (!frame.trim()) continue;
      let eventType = 'message';
      let dataLine = '';
      for (const line of frame.split('\n')) {
        if (line.startsWith('event:')) eventType = line.slice(6).trim();
        else if (line.startsWith('data:')) dataLine += line.slice(5).trim();
      }
      if (!dataLine) continue;
      try {
        const parsed = JSON.parse(dataLine);
        if (eventType === 'user_message') handlers.onUserMessage(parsed as TutorMessage);
        else if (eventType === 'token') handlers.onToken(String(parsed.delta || ''));
        else if (eventType === 'done') handlers.onDone(parsed as TutorMessage);
        else if (eventType === 'error') handlers.onError(String(parsed.error || '生成出错'));
      } catch {
        // ignore chunk parse error
      }
    }
  }
}
