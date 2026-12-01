# Eozilla plugin discovery plan

`gavicore.util.dynimp.get_extensions` loads all registered classes in an
entry-point group. A named lookup is a follow-up for callers that need a single
plugin. [Issue #274](https://github.com/eo-tools/eozilla/issues/274)

## Deferred named lookup

Given an entry-point group, a plugin name, and an expected base class, look up
matching registrations before importing any plugin.

- If no registration matches, report the requested group and name.
- If multiple registrations match, report the conflicting registrations and
  their distributions when available.
- If exactly one registration matches, load only that entry point and validate
  its class against the expected base class.

Test that missing and duplicate names are diagnosed before imports and that an
unloadable registration elsewhere in the group does not block a valid lookup.
