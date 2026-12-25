import { useEffect, useState } from 'react';
import { CheckCircle2, Loader2, XCircle } from 'lucide-react';
import { api } from '../api/client';
import type { QuizAttempt, QuizItem } from '../types/course';

interface QuizTabProps {
  courseId: string;
  moduleId: number;
  quizzes: QuizItem[];
}

export function QuizTab({ courseId, moduleId, quizzes }: QuizTabProps) {
  const [attempts, setAttempts] = useState<Record<number, QuizAttempt>>({});
  const [drafts, setDrafts] = useState<Record<number, string>>({});
  const [submittingIdx, setSubmittingIdx] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setAttempts({});
    setDrafts({});
    setError(null);
    api
      .listQuizAttempts(courseId, moduleId)
      .then((rows) => {
        if (!active) return;
        const map: Record<number, QuizAttempt> = {};
        const dMap: Record<number, string> = {};
        for (const r of rows) {
          map[r.quiz_index] = r;
          dMap[r.quiz_index] = r.user_answer;
        }
        setAttempts(map);
        setDrafts(dMap);
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [courseId, moduleId]);

  const handleSubmit = async (idx: number, answerOverride?: string) => {
    const userAnswer = (answerOverride ?? drafts[idx] ?? '').trim();
    if (!userAnswer) return;
    setSubmittingIdx(idx);
    setError(null);
    try {
      const result = await api.submitQuiz(courseId, moduleId, idx, userAnswer);
      setAttempts((prev) => ({ ...prev, [idx]: result }));
      setDrafts((prev) => ({ ...prev, [idx]: userAnswer }));
    } catch (err) {
      setError(err instanceof Error ? err.message : '提交失败');
    } finally {
      setSubmittingIdx(null);
    }
  };

  if (quizzes.length === 0) {
    return (
      <div className="p-6 text-center text-xs" style={{ color: 'var(--ink-muted)' }}>
        本节暂无随堂测验题。
      </div>
    );
  }

  return (
    <div className="h-full space-y-4 overflow-y-auto p-3.5">
      {error && (
        <div
          className="rounded-md border p-2.5 text-xs"
          style={{
            borderColor: 'var(--danger)',
            backgroundColor: 'var(--danger-soft)',
            color: 'var(--danger)',
          }}
        >
          {error}
        </div>
      )}

      {quizzes.map((q, idx) => {
        const attempt = attempts[idx];
        const draft = drafts[idx] || '';
        const isSubmitting = submittingIdx === idx;

        return (
          <div
            key={idx}
            className="rounded-lg border p-3.5"
            style={{ borderColor: 'var(--border)', backgroundColor: 'var(--bg-sheet)' }}
          >
            <div className="mb-2 flex items-center justify-between gap-2 text-xs">
              <span className="font-semibold" style={{ color: 'var(--accent)' }}>
                第 {idx + 1} 题 · {q.type === 'mcq' ? '选择题' : '简答题'}
              </span>
              {attempt && (
                <span
                  className="inline-flex items-center gap-1 font-medium"
                  style={{
                    color:
                      attempt.is_correct === true
                        ? 'var(--ok)'
                        : attempt.is_correct === false
                          ? 'var(--danger)'
                          : 'var(--audit)',
                  }}
                >
                  {attempt.is_correct === true && <CheckCircle2 className="h-3.5 w-3.5" />}
                  {attempt.is_correct === false && <XCircle className="h-3.5 w-3.5" />}
                  {attempt.score !== null && attempt.score !== undefined
                    ? `${attempt.score} 分`
                    : '已提交'}
                </span>
              )}
            </div>

            <p className="mb-3 text-[13.5px] font-medium leading-relaxed" style={{ color: 'var(--ink)' }}>
              {q.question}
            </p>

            {q.type === 'mcq' ? (
              <div className="space-y-1.5">
                {q.options.map((opt, oIdx) => {
                  const selected = draft === opt;
                  return (
                    <button
                      key={oIdx}
                      type="button"
                      disabled={isSubmitting}
                      onClick={() => void handleSubmit(idx, opt)}
                      className="flex w-full items-start rounded-md border px-3 py-2 text-left text-xs leading-relaxed transition-colors"
                      style={{
                        borderColor: selected ? 'var(--accent)' : 'var(--border)',
                        backgroundColor: selected ? 'var(--accent-soft)' : 'var(--bg-canvas)',
                        color: 'var(--ink)',
                      }}
                    >
                      {opt}
                    </button>
                  );
                })}
              </div>
            ) : (
              <div className="space-y-2">
                <textarea
                  rows={4}
                  value={draft}
                  onChange={(e) => setDrafts((prev) => ({ ...prev, [idx]: e.target.value }))}
                  placeholder="输入你的理解、推导或关键要点…"
                  className="w-full resize-y rounded-md border p-2.5 text-xs leading-relaxed outline-none focus:border-[#1448a8]"
                  style={{
                    borderColor: 'var(--border-strong)',
                    backgroundColor: 'var(--bg-canvas)',
                    color: 'var(--ink)',
                  }}
                />
                <button
                  type="button"
                  disabled={!draft.trim() || isSubmitting}
                  onClick={() => void handleSubmit(idx)}
                  className="inline-flex h-8 items-center gap-1.5 rounded-md px-3 text-xs font-medium text-white disabled:opacity-50"
                  style={{ backgroundColor: 'var(--accent)' }}
                >
                  {isSubmitting && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                  <span>{isSubmitting ? 'AI 批改中…' : attempt ? '重新提交批改' : '提交并由 AI 批改'}</span>
                </button>
              </div>
            )}

            {attempt && (
              <div
                className="mt-3 rounded-md border p-2.5 text-xs leading-relaxed"
                style={{
                  borderColor:
                    attempt.is_correct === true
                      ? 'var(--ok)'
                      : attempt.is_correct === false
                        ? 'var(--danger)'
                        : 'var(--audit)',
                  backgroundColor:
                    attempt.is_correct === true
                      ? 'var(--ok-soft)'
                      : attempt.is_correct === false
                        ? 'var(--danger-soft)'
                        : 'var(--audit-soft)',
                  color: 'var(--ink)',
                }}
              >
                <div className="mb-1 font-semibold">
                  参考答案：{q.answer}
                </div>
                <p className="whitespace-pre-wrap">{attempt.ai_feedback}</p>
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}
