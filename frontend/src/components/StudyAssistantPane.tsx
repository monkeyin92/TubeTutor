import { Code2, GraduationCap, MessageSquareText } from 'lucide-react';
import type { ModuleDetail } from '../types/course';
import { AiTutorTab } from './AiTutorTab';
import { PracticeLabTab } from './PracticeLabTab';
import { QuizTab } from './QuizTab';

export type AssistantTab = 'tutor' | 'quiz' | 'practice';

interface StudyAssistantPaneProps {
  courseId: string;
  activeModule: ModuleDetail | null;
  activeTab: AssistantTab;
  dark: boolean;
  quotedText: string | null;
  onTabChange: (tab: AssistantTab) => void;
  onClearQuote: () => void;
  onModuleUpdated: (mod: ModuleDetail) => void;
  onJumpToTime: (seconds: number) => void;
  onPreviewImage: (src: string, caption: string) => void;
}

export function StudyAssistantPane({
  courseId,
  activeModule,
  activeTab,
  dark,
  quotedText,
  onTabChange,
  onClearQuote,
  onModuleUpdated,
  onJumpToTime,
  onPreviewImage,
}: StudyAssistantPaneProps) {
  return (
    <aside
      className="flex h-full w-[360px] shrink-0 flex-col border-l xl:w-[400px]"
      style={{ borderColor: 'var(--border)', backgroundColor: 'var(--bg-sidebar)' }}
    >
      <div
        className="grid grid-cols-3 border-b text-xs font-medium"
        style={{ borderColor: 'var(--border)', backgroundColor: 'var(--bg-sheet)' }}
      >
        <button
          type="button"
          onClick={() => onTabChange('tutor')}
          className="flex h-10 items-center justify-center gap-1 border-b-2 transition-colors"
          style={{
            borderColor: activeTab === 'tutor' ? 'var(--accent)' : 'transparent',
            color: activeTab === 'tutor' ? 'var(--accent)' : 'var(--ink-muted)',
          }}
        >
          <MessageSquareText className="h-3.5 w-3.5" />
          <span>AI 私教</span>
        </button>
        <button
          type="button"
          onClick={() => onTabChange('quiz')}
          className="flex h-10 items-center justify-center gap-1 border-b-2 transition-colors"
          style={{
            borderColor: activeTab === 'quiz' ? 'var(--accent)' : 'transparent',
            color: activeTab === 'quiz' ? 'var(--accent)' : 'var(--ink-muted)',
          }}
        >
          <GraduationCap className="h-3.5 w-3.5" />
          <span>测验{activeModule ? `(${activeModule.quizzes.length})` : ''}</span>
        </button>
        <button
          type="button"
          onClick={() => onTabChange('practice')}
          className="flex h-10 items-center justify-center gap-1 border-b-2 transition-colors"
          style={{
            borderColor: activeTab === 'practice' ? 'var(--accent)' : 'transparent',
            color: activeTab === 'practice' ? 'var(--accent)' : 'var(--ink-muted)',
          }}
        >
          <Code2 className="h-3.5 w-3.5" />
          <span>实战练手</span>
        </button>
      </div>

      <div className="min-h-0 flex-1">
        {!activeModule ? (
          <div className="p-6 text-center text-xs leading-relaxed" style={{ color: 'var(--ink-muted)' }}>
            请先在左侧选择一个学习小节，即可启用专属 AI 私教、随堂测验与三模式实战编码练手台。
          </div>
        ) : activeTab === 'tutor' ? (
          <AiTutorTab
            courseId={courseId}
            moduleId={activeModule.id}
            frameCount={activeModule.bound_frames.length}
            dark={dark}
            quotedText={quotedText}
            onClearQuote={onClearQuote}
            onJumpToTime={onJumpToTime}
            onPreviewImage={onPreviewImage}
          />
        ) : activeTab === 'quiz' ? (
          <QuizTab
            courseId={courseId}
            moduleId={activeModule.id}
            quizzes={activeModule.quizzes}
          />
        ) : (
          <PracticeLabTab
            courseId={courseId}
            module={activeModule}
            onModuleUpdated={onModuleUpdated}
          />
        )}
      </div>
    </aside>
  );
}
