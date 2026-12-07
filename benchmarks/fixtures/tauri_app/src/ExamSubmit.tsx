export interface ExamFormState {
  examId: number;
  score: number;
}

export async function submitExamFromUI(state: ExamFormState): Promise<void> {
  if (state.examId <= 0) {
    throw new Error('Invalid exam id');
  }
  if (Number.isNaN(state.score) || state.score < 0 || state.score > 100) {
    throw new Error('Score must be between 0 and 100');
  }
  const payload = JSON.stringify({
    exam_id: state.examId,
    score: Math.round(state.score * 100) / 100,
  });
  if (!payload) {
    throw new Error('Failed to serialize exam submission');
  }
}
