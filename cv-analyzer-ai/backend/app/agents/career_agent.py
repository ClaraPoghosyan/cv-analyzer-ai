"""Agent 5 - Recommendation and Career Development Agent.

    1. Planning (deterministic): skill gaps, learning path, certifications, CV improvements and
       suitable roles are computed from the outputs of Agents 1-4 (`app.services.career_planner`).
    2. Narrative (Claude): a personalised summary and action plan written strictly from those
       computed facts. If the AI call fails, the agent falls back to a rule-based narrative
       instead of failing, and reports `narrative_source = "rule_based"`.
"""

import json
from typing import ClassVar

from pydantic import BaseModel

from app.agents.base_agent import BaseAgent
from app.exceptions import AppError
from app.models.analysis import MatchAnalysis
from app.models.candidate import CandidateProfile, CVValidationReport
from app.models.career import CareerNarrative, CareerReport
from app.models.job import JobInsights, JobRequirements
from app.models.ml import MLAnalysis
from app.services.career_planner import build_career_report

CAREER_SYSTEM_PROMPT = """\
You are a career development advisor for technology professionals.
You receive a JSON document with facts computed by other agents: the target job, the match score,
prioritised skill gaps, a learning path, suggested certifications, CV improvements and the reference
roles closest to the candidate's profile (found by a machine learning model).

Write:
- summary: three to five sentences assessing the candidate's position for this job and their broader
  career direction, consistent with the given score and gaps.
- action_plan: four to seven concrete next steps, most impactful first, each one or two sentences.

Rules:
- Use only the provided facts. Do not invent skills, experience, employers, courses, certifications,
  URLs or numbers. Refer to resources and certifications only by the names given.
- Never suggest claiming skills or experience the candidate does not have.
- Write in clear, encouraging, professional English, addressing the candidate as "you".
"""


class CareerInput(BaseModel):
    candidate: CandidateProfile
    job: JobRequirements
    match: MatchAnalysis
    job_insights: JobInsights | None = None
    ml: MLAnalysis | None = None
    validation: CVValidationReport | None = None


class CareerAgent(BaseAgent[CareerInput, CareerReport]):
    name: ClassVar[str] = "Career Development Agent"
    description: ClassVar[str] = "Generating career recommendations and learning paths..."
    input_type: ClassVar[type] = CareerInput
    output_type: ClassVar[type[CareerReport]] = CareerReport
    system_prompt: ClassVar[str] = CAREER_SYSTEM_PROMPT

    async def execute(self, agent_input: CareerInput) -> CareerReport:
        report = build_career_report(
            candidate=agent_input.candidate,
            job=agent_input.job,
            match=agent_input.match,
            insights=agent_input.job_insights,
            ml=agent_input.ml,
            validation=agent_input.validation,
        )
        if self.ai_service is None:
            return report
        try:
            narrative = await self.ai_service.generate_structured(
                agent_name=self.name,
                system_prompt=self.system_prompt,
                user_content=self._build_prompt(agent_input, report),
                output_model=CareerNarrative,
            )
        except AppError as exc:
            self.logger.warning("career_narrative_fallback", extra={"agent": self.name, "error_code": exc.code})
            return report
        return report.model_copy(
            update={"summary": narrative.summary, "action_plan": narrative.action_plan, "narrative_source": "ai"}
        )

    @staticmethod
    def _build_prompt(agent_input: CareerInput, report: CareerReport) -> str:
        facts = {
            "target_job": {
                "title": agent_input.job.job_title,
                "seniority": agent_input.job.seniority,
            },
            "candidate": {
                "summary": agent_input.candidate.summary,
                "total_experience_years": agent_input.candidate.total_experience_years,
                "skills": agent_input.candidate.skills,
                "certifications": agent_input.candidate.certifications,
            },
            "match_score": agent_input.match.overall_match_score,
            "strengths": agent_input.match.strengths,
            "skill_gaps": [gap.model_dump() for gap in report.skill_gaps],
            "learning_path": [
                {"skill": step.skill, "phase": step.phase, "resources": [r.title for r in step.resources]}
                for step in report.learning_path
            ],
            "certifications": [cert.model_dump() for cert in report.certifications],
            "cv_improvements": [item.model_dump() for item in report.cv_improvements],
            "closest_roles": [role.model_dump() for role in report.suitable_roles],
        }
        return f"Write the career development narrative.\n\n<facts>\n{json.dumps(facts, indent=1)}\n</facts>"
