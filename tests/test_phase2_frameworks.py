"""Phase 2 unit tests: Rust extractor, framework intelligence, and --lang filtering."""

from __future__ import annotations

import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import extract_skeleton  # noqa: E402


class TestRustExtraction(unittest.TestCase):
    """Tests for Rust (.rs) structural skeleton extraction and Tauri tagging."""

    def test_rust_structs_enums_traits_impls_and_tauri_commands(self) -> None:
        source = r'''
use std::collections::HashMap;
use serde::Serialize;

pub const MAX_WORKERS: usize = 16;
pub static APP_NAME: &str = "Hydrogen";
pub type AppResult<T> = Result<T, String>;

#[derive(Debug, Clone, Serialize)]
pub struct ExamRecord<T> {
    pub id: u64,
    pub title: String,
    pub payload: T,
}

struct InternalCache {
    entries: HashMap<String, String>,
}

#[derive(Debug)]
pub enum SyncState {
    Idle,
    Running { progress: u8 },
    Failed(String),
}

pub trait Repository<T> {
    fn find_by_id(&self, id: u64) -> Option<T>;
    fn default_count(&self) -> usize {
        let hidden_var = 42;
        hidden_var
    }
}

impl<T: Clone> Repository<T> for ExamRecord<T> {
    pub fn find_by_id(&self, id: u64) -> Option<T> {
        let _secret_impl = r#"{"ignore": "this"}"#;
        /* nested /* block comment */ still ignored */
        if self.id == id {
            Some(self.payload.clone())
        } else {
            None
        }
    }

    async fn refresh<'a>(&'a mut self, token: &'a str) -> AppResult<()> {
        let _unused = token;
        Ok(())
    }
}

#[tauri::command]
pub async fn submit_exam(
    state: tauri::State<'_, InternalCache>,
    exam_id: i64,
) -> Result<String, String> {
    let secret_body = format!("submitted_{}", exam_id);
    Ok(secret_body)
}

#[tauri::command]
fn ping_desktop() -> &'static str {
    "pong_secret_body"
}

fn private_helper() -> i32 {
    999
}
'''
        skeleton, tags = extract_skeleton.extract_rust_skeleton_with_tags(source)

        self.assertEqual(tags, ["[Tauri Commands]"])
        self.assertIn("pub const MAX_WORKERS: usize = 16;", skeleton)
        self.assertIn('pub static APP_NAME: &str = "Hydrogen";', skeleton)
        self.assertIn("pub type AppResult<T> = Result<T, String>;", skeleton)

        self.assertIn("#[derive(Debug, Clone, Serialize)]", skeleton)
        self.assertIn("pub struct ExamRecord<T>", skeleton)
        self.assertIn("pub payload: T,", skeleton)
        self.assertIn("struct InternalCache", skeleton)
        self.assertIn("pub enum SyncState", skeleton)

        self.assertIn("pub trait Repository<T> {", skeleton)
        self.assertIn("fn find_by_id(&self, id: u64) -> Option<T>;", skeleton)
        self.assertIn("fn default_count(&self) -> usize { /* ... */ }", skeleton)

        self.assertIn("impl<T: Clone> Repository<T> for ExamRecord<T> {", skeleton)
        self.assertIn(
            "async fn refresh<'a>(&'a mut self, token: &'a str) -> AppResult<()> { /* ... */ }",
            skeleton,
        )

        self.assertIn("#[tauri::command]", skeleton)
        self.assertIn(
            "pub async fn submit_exam( state: tauri::State<'_, InternalCache>, exam_id: i64, ) -> Result<String, String> { /* ... */ }",
            skeleton,
        )
        self.assertIn("fn ping_desktop() -> &'static str { /* ... */ }", skeleton)

        # Stripped bodies and private helper excluded
        self.assertNotIn("_secret_impl", skeleton)
        self.assertNotIn("hidden_var", skeleton)
        self.assertNotIn("secret_body", skeleton)
        self.assertNotIn("pong_secret_body", skeleton)
        self.assertNotIn("private_helper", skeleton)


class TestFrameworkIntelligence(unittest.TestCase):
    """Tests for Django, DRF, FastAPI, Next.js App Router, and Tauri header tags."""

    def test_django_models_serializers_urls_and_fastapi_tags(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            exams = root / "apps" / "exams"
            exams.mkdir(parents=True)

            (exams / "models.py").write_text(
                "from django.db import models\n\n"
                "class Exam(models.Model):\n"
                "    title = models.CharField(max_length=200)\n",
                encoding="utf-8",
            )
            (exams / "serializers.py").write_text(
                "from rest_framework import serializers\n\n"
                "class ExamSerializer(serializers.ModelSerializer):\n"
                "    class Meta:\n"
                "        fields = ['id', 'title']\n",
                encoding="utf-8",
            )
            (exams / "urls.py").write_text(
                "from django.urls import path, re_path, include\n"
                "from . import views\n\n"
                "urlpatterns = [\n"
                "    path('', views.ExamListView.as_view(), name='exam-list'),\n"
                "    path('<int:pk>/', views.exam_detail, name='exam-detail'),\n"
                "    re_path(r'^archive/(?P<year>[0-9]{4})/$', views.archive_view, name='archive'),\n"
                "    path('nested/', include('apps.exams.nested_urls')),\n"
                "]\n",
                encoding="utf-8",
            )
            (root / "api_routes.py").write_text(
                "from fastapi import APIRouter\n\n"
                "router = APIRouter()\n\n"
                "@router.get('/health')\n"
                "async def health_check() -> dict[str, str]:\n"
                "    return {'status': 'ok'}\n",
                encoding="utf-8",
            )

            out_buf = io.StringIO()
            extract_skeleton.run_extraction(root, out=out_buf)
            stdout = out_buf.getvalue()

            self.assertIn("## `apps/exams/models.py` [Django Models]", stdout)
            self.assertIn("## `apps/exams/serializers.py` [DRF Serializers]", stdout)
            self.assertIn("## `apps/exams/urls.py` [Django URLs]", stdout)
            self.assertIn("urlpatterns = [", stdout)
            self.assertIn("path('', views.ExamListView.as_view(), name='exam-list'),", stdout)
            self.assertIn("path('<int:pk>/', views.exam_detail, name='exam-detail'),", stdout)
            self.assertIn("re_path(", stdout)
            self.assertIn("include('apps.exams.nested_urls')", stdout)
            self.assertIn("## `api_routes.py` [FastAPI Routes]", stdout)

    def test_nextjs_app_router_path_resolution(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            files = {
                "src/app/dashboard/[id]/page.tsx": "export default function DashboardPage() { return null; }\n",
                "src/app/(marketing)/pricing/page.tsx": "export default function PricingPage() { return null; }\n",
                "src/app/api/auth/route.ts": "export async function POST() { return Response.json({}); }\n",
                "src/app/(auth)/layout.tsx": "export default function AuthLayout() { return null; }\n",
                "src/app/loading.tsx": "export default function Loading() { return null; }\n",
                "src/app/error.tsx": "export default function ErrorBoundary() { return null; }\n",
                "src/middleware.ts": "export function middleware() { return null; }\n",
            }
            for rel, content in files.items():
                fpath = root / rel
                fpath.parent.mkdir(parents=True, exist_ok=True)
                fpath.write_text(content, encoding="utf-8")

            out_buf = io.StringIO()
            extract_skeleton.run_extraction(root, out=out_buf)
            stdout = out_buf.getvalue()

            self.assertIn("## `src/app/dashboard/[id]/page.tsx` [Next.js Page: /dashboard/[id]]", stdout)
            self.assertIn("## `src/app/(marketing)/pricing/page.tsx` [Next.js Page: /pricing]", stdout)
            self.assertIn("## `src/app/api/auth/route.ts` [Next.js API Route: /api/auth]", stdout)
            self.assertIn("## `src/app/(auth)/layout.tsx` [Next.js Layout: /]", stdout)
            self.assertIn("## `src/app/loading.tsx` [Next.js Loading: /]", stdout)
            self.assertIn("## `src/app/error.tsx` [Next.js Error: /]", stdout)
            self.assertIn("## `src/middleware.ts` [Next.js Middleware]", stdout)


class TestLangFilteringCLI(unittest.TestCase):
    """Tests for --lang CLI flag and validation."""

    def test_lang_filtering_combinations(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "backend.py").write_text("PY_CONST = 1\n", encoding="utf-8")
            (root / "client.ts").write_text("export interface User { id: string; }\n", encoding="utf-8")
            (root / "widget.tsx").write_text("export const View = () => { return null; };\n", encoding="utf-8")
            (root / "lib.rs").write_text("pub fn core_init() {}\n", encoding="utf-8")

            script_path = Path(__file__).resolve().parents[1] / "scripts" / "extract_skeleton.py"

            # Filter to Rust only
            proc_rs = subprocess.run(
                [sys.executable, str(script_path), str(root), "--lang", "rs", "--stats"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_rs.returncode, 0, msg=proc_rs.stderr)
            self.assertIn("Files: 1", proc_rs.stderr)
            self.assertIn("pub fn core_init()", proc_rs.stdout)
            self.assertNotIn("PY_CONST", proc_rs.stdout)
            self.assertNotIn("interface User", proc_rs.stdout)

            # Filter to python + typescript via full names
            proc_py_ts = subprocess.run(
                [sys.executable, str(script_path), str(root), "--lang", "python,typescript", "--stats"],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc_py_ts.returncode, 0, msg=proc_py_ts.stderr)
            self.assertIn("Files: 3", proc_py_ts.stderr)
            self.assertIn("PY_CONST = 1", proc_py_ts.stdout)
            self.assertIn("interface User", proc_py_ts.stdout)
            self.assertIn("export const View", proc_py_ts.stdout)
            self.assertNotIn("core_init", proc_py_ts.stdout)

    def test_invalid_lang_filter_returns_error(self) -> None:
        script_path = Path(__file__).resolve().parents[1] / "scripts" / "extract_skeleton.py"
        proc = subprocess.run(
            [sys.executable, str(script_path), ".", "--lang", "py,brainfuck"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("Unknown language filter(s): brainfuck", proc.stderr)
        self.assertEqual(proc.stdout, "")


if __name__ == "__main__":
    unittest.main()
