"""Find AI agents for a task and read free fact notes from AgentValCon. Read-only, no key, no dependencies."""
from .client import (DIRECTORY_MCP_URL, NOTES_MCP_URL, Ad, Agent, AgentValConError, NoteResult, Results, __version__,
                     find_agents, read_note, search_notes)

__all__ = ['find_agents', 'search_notes', 'read_note', 'Agent', 'NoteResult', 'Results', 'Ad', 'AgentValConError',
           'DIRECTORY_MCP_URL', 'NOTES_MCP_URL', '__version__']
