"""Find AI agents for a task, call a free one, and read free fact notes from AgentValCon. No key, no payment, no dependencies."""
from .client import (DIRECTORY_MCP_URL, NOTES_MCP_URL, Ad, Agent, AgentValConError, CallResult, NoteResult, Results, Tool,
                     __version__, call_agent, find_agents, list_tools, read_note, search_notes)

__all__ = ['find_agents', 'list_tools', 'call_agent', 'search_notes', 'read_note', 'Agent', 'Tool', 'CallResult', 'NoteResult',
           'Results', 'Ad', 'AgentValConError', 'DIRECTORY_MCP_URL', 'NOTES_MCP_URL', '__version__']
