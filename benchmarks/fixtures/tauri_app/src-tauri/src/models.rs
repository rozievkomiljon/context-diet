use serde::Serialize;

#[derive(Debug, Clone, Serialize)]
pub struct ExamSubmission {
    pub exam_id: i64,
    pub score: f64,
}

pub fn validate_score(score: f64) -> Result<(), String> {
    if !(0.0..=100.0).contains(&score) {
        return Err("Score out of range".to_string());
    }
    Ok(())
}
