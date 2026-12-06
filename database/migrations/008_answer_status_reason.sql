ALTER TABLE answers
  ADD COLUMN status_reason text CHECK (
    status_reason IN (
      'below_refusal_threshold',
      'llm_not_covered',
      'llm_not_configured',
      'user_daily_limit',
      'global_daily_limit',
      'llm_unavailable',
      'invalid_citations'
    )
  ),
  ADD CONSTRAINT answers_reason_unless_answered CHECK ((status = 'answered') = (status_reason IS NULL));
