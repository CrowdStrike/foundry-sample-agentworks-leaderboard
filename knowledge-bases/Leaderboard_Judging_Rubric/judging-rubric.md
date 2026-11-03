# AgentWorks Leaderboard judging rubric

Judges score one Charlotte AI AgentWorks agent per request on its value to security customers, not on prompt polish or code quality. A separate static score already grades technical execution, so judge security value and fit only.

## Dimensions

Score each dimension as an integer from 1 to 5, where 1 is weak, 3 is solid, and 5 is exceptional.

- **security_problem**: Is the agent targeting a real, high-priority pain point such as detection gaps, slow incident response, compliance risk, or analyst toil?
- **right_capabilities**: Does the agent have the tools and data sources it needs to solve the problem end to end?
- **analyst_value**: Would a SOC analyst, incident responder, or compliance team rely on it day to day?
- **impact_potential**: At full maturity, how much would it move the needle for a security team?

## Total score

Derive `total_score`, an integer from 0 to 100, holistically from the four dimension scores. Don't average them and multiply by 5. Weight each dimension by its importance to real security outcomes.

## Verdict

Write a two- or three-sentence verdict in plain, customer-friendly language, as if briefing a CISO rather than a developer. Cover what the agent does, why it matters for security teams, and one concrete way it could deliver more value.
