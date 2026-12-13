# Trimlight Development Safety Rules

This is an offline development copy of a production Trimlight Edge application.

- Never connect to the live Trimlight controller or Trimlight cloud API.
- Never execute application scripts, Flask servers, or controller commands.
- Never modify production zones, presets, schedules, or effects.
- Never request, display, copy, or commit API credentials or secrets.
- Do not install packages or access external systems without explicit approval.
- Begin with source-code analysis only.
- Do not modify project files without explicit approval.
- Do not execute shell commands unless separately authorized.
- Use mock data for all future testing.
