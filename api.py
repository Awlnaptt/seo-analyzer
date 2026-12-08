"""API FastAPI tipis di atas mesin audit yang sama dengan dashboard Streamlit.

Jalankan: uvicorn api:app --reload
shortcut: tanpa autentikasi dan tanpa batas domain, jadi hanya jalankan di jaringan lokal atau yang kamu percaya.
"""

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from seoaudit.analysis import run_audit
from seoaudit.crawler import CrawlConfig
from seoaudit.keywords import parse_targets

app = FastAPI(title="SEO Analyzer API")


class AuditRequest(BaseModel):
    url: str
    max_pages: int = Field(30, ge=1, le=200)
    keywords: str = ""
    check_external: bool = False


@app.post("/audit")
def audit(req: AuditRequest) -> dict:
    if not req.url.startswith(("http://", "https://")):
        raise HTTPException(422, "URL harus diawali http:// atau https://")
    config = CrawlConfig(start_url=req.url, max_pages=req.max_pages)
    result = run_audit(config, parse_targets(req.keywords), check_external=req.check_external)
    return {
        "ringkasan": result.summary,
        "kanibal": result.kanibal_df.to_dict(orient="records"),
        "keyword": result.keywords_df.to_dict(orient="records"),
    }
