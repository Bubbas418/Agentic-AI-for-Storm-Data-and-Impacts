# Security and responsible reporting

This is a university research project, not a production emergency-response service. Its storm impact predictions are experimental and must not be used as official weather warnings or emergency guidance. For active hazards, rely on the National Weather Service and local emergency authorities.

## Reporting vulnerabilities

If you discover a vulnerability or exposed credential, **do not include secrets or exploit details in a public GitHub issue**. Contact the repository maintainers through an existing private team channel, or use GitHub's private vulnerability reporting feature if it has been enabled for this repository.

## Credentials and data

- Keep Supabase database passwords and Anthropic API keys in a local `.env` file. `.env` is ignored by Git.
- Never commit database URLs containing credentials, tokens, or privately shared artifact links.
- Use least-privilege credentials and read-only access for agent-generated SQL.
- Review and rotate any credentials that may have been exposed.
- The shared Supabase dataset and local model/index artifacts require separate access controls.

## Project safeguards and limitations

The agent limits SQL to read-only queries, enforces query timeouts and response-row limits, and caps its number of tool calls. These controls are not a guarantee of safety. Tool outputs and retrieved narratives should be treated as untrusted data, and cited facts must be checked against the underlying records.

No security response time or support window is promised for this course project.
