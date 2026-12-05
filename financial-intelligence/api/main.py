from pathlib import Path

from fastapi import APIRouter, FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from api.living import router as living_router, workspace_error_handler
from api.mission import router as mission_router
from fixtures.profiles import FictionalProfile, fictional_profiles
from scoring.config import SCORING_VERSION
from scoring.engines import Score
from scoring.onboarding import Questionnaire, SectorTemplate, build_questionnaire, sector_templates
from scoring.readiness import Readiness
from scoring.schemas import FinancialProfile, Segment
from scoring.service import (
    AssessmentRequest, AssessmentResponse, AssessmentSection, IntelligenceAssessment, ScoreExplanations,
    assess_intelligence, assess_profile,
)
from scoring.workspace import WorkspaceError


DEMO = Path(__file__).resolve().parent.parent / "demo"
app = FastAPI(
    title="FinAll Wallet / Jisra AI",
    version=SCORING_VERSION,
    description="Local demonstration with fictional inputs and no authentication.",
)
scoring = APIRouter(prefix="/api/v1/scoring", tags=["scoring"])


@scoring.get("/onboarding/sectors")
def list_sectors(segment: Segment | None = None) -> list[SectorTemplate]:
    return sector_templates(segment)


@scoring.post("/onboarding/questionnaire")
def questionnaire(profile: FinancialProfile) -> Questionnaire:
    return build_questionnaire(profile)


@scoring.post("/assessments")
def assessment(request: AssessmentRequest) -> AssessmentResponse:
    return assess_profile(request)


@scoring.post("/intelligence")
def intelligence(request: AssessmentRequest) -> IntelligenceAssessment:
    return assess_intelligence(request)


@scoring.post("/financial-dna")
def financial_dna(request: AssessmentRequest) -> AssessmentSection[dict[str, Score]]:
    data = assess_intelligence(request, include_counterfactuals=False)
    return AssessmentSection(assessment=data.assessment, result=data.financial_dna)


@scoring.post("/credit-score")
def credit_score(request: AssessmentRequest) -> AssessmentSection[Score]:
    data = assess_intelligence(request, include_counterfactuals=False)
    return AssessmentSection(assessment=data.assessment, result=data.credit)


@scoring.post("/financial-health")
def financial_health(request: AssessmentRequest) -> AssessmentSection[Score]:
    data = assess_intelligence(request, include_counterfactuals=False)
    return AssessmentSection(assessment=data.assessment, result=data.financial_health)


@scoring.post("/credit-readiness")
def credit_readiness(request: AssessmentRequest) -> AssessmentSection[Readiness]:
    data = assess_intelligence(request, include_counterfactuals=False)
    return AssessmentSection(assessment=data.assessment, result=data.credit_readiness)


@scoring.post("/score-explanations")
def score_explanations(request: AssessmentRequest) -> AssessmentSection[ScoreExplanations]:
    data = assess_intelligence(request)
    return AssessmentSection(assessment=data.assessment, result=ScoreExplanations(
        **data.explanations.model_dump(), credit=data.credit, financial_health=data.financial_health,
    ))


@app.get("/demo/fictional-profiles", tags=["local demo"])
def demo_profiles() -> list[FictionalProfile]:
    return fictional_profiles()


@app.get("/", include_in_schema=False)
def demo_page() -> FileResponse:
    return FileResponse(DEMO / "index.html")


app.include_router(scoring)
app.include_router(living_router)
app.include_router(mission_router)
app.add_exception_handler(WorkspaceError, workspace_error_handler)
app.mount("/assets", StaticFiles(directory=DEMO), name="demo assets")
