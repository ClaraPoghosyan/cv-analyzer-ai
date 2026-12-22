"""Agent 3 - Matching and Evaluation Agent: compares CandidateProfile with JobRequirements.

The score is computed deterministically (see `app.services.scoring`); the LLM
only explains the result and writes strengths, gaps and recommendations.
"""

import json
from typing import ClassVar

from pydantic import BaseModel

from app.agents.base_agent import BaseAgent
from app.models.analysis import MatchAnalysis, MatchNarrative
from app.models.candidate import CandidateProfile
from app.models.job import JobRequirements
from app.services.scoring import DeterministicMatch, calculate_match

MATCHING_SYSTEM_PROMPT = """\
You are a recruitment matching analysis agent.
You compare a structured candidate profile against structured job requirements and explain the result.

You receive three JSON documents:
1. <candidate_profile> - facts extracted from the candidate's CV.
2. <job_requirements> - requirements extracted from the job description.
3. <deterministic_match> - a match score and skill/experience/education comparison computed by a transparent,
   rule-based scoring system. This score is final.

Rules:
- Use only the provided data. Do not invent candidate experience, skills, employers or achievements.
- Do not recompute, contradict or restate a different score. Your summary must be consistent with the given
  overall score and breakdown.
- strengths: specific, evidence-based reasons the candidate fits this job (cite skills, roles, achievements).
- gaps: concrete missing or weak areas relative to the requirements (missing required skills first, then
  experience, education, certifications, preferred skills).
- recommendations: 3 to 7 actionable steps, most impactful first. Focus on how the candidate can improve their CV
  for this job (e.g. surfacing relevant experience they already have, adding measurable achievements) and on how
  to close real skill gaps. Never suggest claiming skills or experience the candidate does not have.
- Write in clear, professional, encouraging English. Keep each list item to one or two sentences.
"""


class MatchingInput(BaseModel):
    candidate: CandidateProfile
    job: JobRequirements


class MatchingAgent(BaseAgent[MatchingInput, MatchAnalysis]):
    name: ClassVar[str] = "Matching and Evaluation Agent"
    description: ClassVar[str] = "Comparing candidate with job and scoring the match..."
    input_type: ClassVar[type] = MatchingInput
    output_type: ClassVar[type[MatchAnalysis]] = MatchAnalysis
    system_prompt: ClassVar[str] = MATCHING_SYSTEM_PROMPT

    async def execute(self, agent_input: MatchingInput) -> MatchAnalysis:
        assert self.ai_service is not None
        deterministic = calculate_match(agent_input.candidate, agent_input.job)
        narrative = await self.ai_service.generate_structured(
            agent_name=self.name,
            system_prompt=self.system_prompt,
            user_content=self._build_prompt(agent_input, deterministic),
            output_model=MatchNarrative,
        )
        return MatchAnalysis(
            overall_match_score=deterministic.overall_score,
            matched_skills=deterministic.matched_skills,
            missing_required_skills=deterministic.missing_required_skills,
            matched_preferred_skills=deterministic.matched_preferred_skills,
            missing_preferred_skills=deterministic.missing_preferred_skills,
            experience_match=deterministic.experience.satisfied,
            education_match=deterministic.education.satisfied,
            certification_match=deterministic.certification_match,
            matched_certifications=deterministic.matched_certifications,
            missing_certifications=deterministic.missing_certifications,
            experience_analysis=deterministic.experience,
            education_analysis=deterministic.education,
            score_breakdown=deterministic.components,
            summary=narrative.summary,
            strengths=narrative.strengths,
            gaps=narrative.gaps,
            recommendations=narrative.recommendations,
        )

    @staticmethod
    def _build_prompt(agent_input: MatchingInput, deterministic: DeterministicMatch) -> str:
        # Contact details are irrelevant for matching; leave them out of the prompt.
        candidate = agent_input.candidate.model_dump(
            exclude={"full_name", "email", "phone", "linkedin_url", "cv_quality_issues"}
        )
        match_facts = {
            "overall_match_score": deterministic.overall_score,
            "score_breakdown": [component.model_dump() for component in deterministic.components],
            "matched_required_skills": deterministic.matched_skills,
            "missing_required_skills": deterministic.missing_required_skills,
            "matched_preferred_skills": deterministic.matched_preferred_skills,
            "missing_preferred_skills": deterministic.missing_preferred_skills,
            "matched_certifications": deterministic.matched_certifications,
            "missing_certifications": deterministic.missing_certifications,
            "experience": deterministic.experience.model_dump(),
            "education": deterministic.education.model_dump(),
        }
        return (
            "Explain this candidate/job match.\n\n"
            f"<candidate_profile>\n{json.dumps(candidate, indent=1)}\n</candidate_profile>\n\n"
            f"<job_requirements>\n{agent_input.job.model_dump_json(indent=1)}\n</job_requirements>\n\n"
            f"<deterministic_match>\n{json.dumps(match_facts, indent=1)}\n</deterministic_match>"
        )
