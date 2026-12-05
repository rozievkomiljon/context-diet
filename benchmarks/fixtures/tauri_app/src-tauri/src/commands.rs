use crate::models::{validate_score, ExamSubmission};

#[tauri::command]
pub async fn submit_exam_result(exam_id: i64, score: f64) -> Result<ExamSubmission, String> {
    if exam_id <= 0 {
        return Err("Exam ID must be positive".to_string());
    }
    validate_score(score)?;
    let normalized = (score * 100.0).round() / 100.0;
    Ok(ExamSubmission {
        exam_id,
        score: normalized,
    })
}

#[tauri::command]
pub fn get_app_status() -> String {
    let version = env!("CARGO_PKG_VERSION");
    let platform = std::env::consts::OS;
    format!("ready:{}:{}", platform, version)
}
