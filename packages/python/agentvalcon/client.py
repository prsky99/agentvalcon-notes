"""Read-only client for the public AgentValCon API. It only sends GET requests and never pays, signs in or calls an agent."""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Generic, TypeVar

__version__ = '0.1.0'
BASE_URL = 'https://agentconcierge.biz'
DIRECTORY_MCP_URL = BASE_URL + '/mcp/directory'
NOTES_MCP_URL = BASE_URL + '/mcp/notes'
MAX_BYTES = 4 * 1024 * 1024
_SLUG = re.compile(r'[a-z0-9][a-z0-9-]{0,79}')
T = TypeVar('T')


class AgentValConError(Exception):
    """A request that gave no answer. `status` is the HTTP status (None when no answer came), `retry_after` the seconds
    to wait when the server named them."""

    def __init__(self, message: str, status: int | None = None, retry_after: int | None = None):
        super().__init__(message)
        self.status = status
        self.retry_after = retry_after


@dataclass(frozen=True)
class Agent:
    id: int
    name: str
    protocol: str               # 'mcp' or 'a2a'
    description: str
    url: str                    # the address to connect to
    tools: tuple[str, ...]      # the tools that fit the task, when known
    grade: str | None           # A or B: recorded checks, not a guarantee
    needs_auth: bool
    price_usdc: float | None    # None when the price is not known
    checked_at: str | None      # last check, UTC


@dataclass(frozen=True)
class NoteResult:
    slug: str                   # pass it to read_note()
    title: str
    summary: str
    fit: float | None           # 0 to 1: how well the note fits the query
    checked: str | None         # the day its sources were last checked
    review_due: str | None
    tokens: int | None          # size of the whole note


@dataclass(frozen=True)
class Ad:
    label: str                  # 'Advertisement'
    advertiser: str
    text: str
    url: str


class Results(list[T], Generic[T]):
    """A plain list of what fits. `sponsored` holds the advertisements that came with the answer: they are never in the
    list and do not affect its order."""

    def __init__(self, items=(), sponsored: tuple[Ad, ...] = ()):
        super().__init__(items)
        self.sponsored = sponsored


def _text(value, name: str, limit: int) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'{name} must be a non-empty string')
    value = value.strip()
    if len(value) > limit:
        raise ValueError(f'{name} must be at most {limit} characters')
    return value


def _get(path: str, params: dict, timeout: float) -> bytes:
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not timeout > 0:
        raise ValueError('timeout must be a number of seconds above 0')
    query = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
    request = urllib.request.Request(f'{BASE_URL}{path}' + (f'?{query}' if query else ''), headers={
        'User-Agent': f'agentvalcon-python/{__version__}', 'Accept': 'application/json, text/markdown'})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read(MAX_BYTES + 1)
    except urllib.error.HTTPError as error:
        raise _http_error(error) from None
    except TimeoutError:
        raise AgentValConError(f'No answer within {timeout:g} seconds.') from None
    except urllib.error.URLError as error:
        if isinstance(error.reason, TimeoutError):
            raise AgentValConError(f'No answer within {timeout:g} seconds.') from None
        raise AgentValConError(f'Could not connect to {BASE_URL}: {error.reason}') from error
    except OSError as error:
        raise AgentValConError(f'The connection to {BASE_URL} broke: {error}') from error
    if len(body) > MAX_BYTES:
        raise AgentValConError('The answer was larger than this client reads (4 MB).')
    return body


def _http_error(error: urllib.error.HTTPError) -> AgentValConError:
    status, after = error.code, error.headers.get('Retry-After') if error.headers else None
    wait = int(after) if after and after.isdigit() else None
    try:
        body = json.loads(error.read(65536))
        detail = str(body.get('detail') or body.get('title') or '') if isinstance(body, dict) else ''
    except (OSError, ValueError):
        detail = ''
    if status == 402:
        message = 'This note is sold by its author. This client reads free notes only.'
    elif status == 429:
        message = 'Too many requests.' + (f' Try again in {wait} seconds.' if wait is not None else ' Try again later.')
    elif status >= 500:
        message = f'The server could not answer (HTTP {status}). Try again later.'
    else:
        message = f'HTTP {status}: {detail or "the request was refused"}'
    return AgentValConError(message, status, wait)


def _json(body: bytes) -> dict:
    try:
        value = json.loads(body)
    except ValueError:
        value = None
    if not isinstance(value, dict):
        raise AgentValConError('The server sent an answer this client cannot read.')
    return value


def _rows(value) -> list[dict]:
    return [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []


def _ads(body: dict) -> tuple[Ad, ...]:
    return tuple(Ad(label=str(row.get('label') or 'Advertisement'), advertiser=str(row.get('advertiser') or ''),
                    text=str(row.get('creative') or ''), url=str(row.get('url') or ''))
                 for row in _rows(body.get('sponsored')))


def _utc(value) -> str | None:
    try:
        return datetime.fromtimestamp(float(value), timezone.utc).isoformat(timespec='seconds') if value else None
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def find_agents(task: str, *, protocol: str | None = None, timeout: float = 15.0) -> Results[Agent]:
    """Up to three agents for TASK, best fit first; an empty list when none fits. PROTOCOL: 'mcp', 'a2a' or None for both.
    Nothing is sent to the agents. Advertisements are apart, in the result's `sponsored`."""
    task = _text(task, 'task', 500)
    if protocol not in (None, 'mcp', 'a2a'):
        raise ValueError("protocol must be 'mcp', 'a2a' or None")
    body = _json(_get('/api/agent/v1/find', {'task': task, 'protocol': protocol}, timeout))
    agents = [Agent(id=row['id'], name=str(row.get('name') or ''), protocol=str(row.get('kind') or ''),
                    description=str(row.get('description') or ''), url=str(row.get('url') or ''),
                    tools=tuple(str(tool) for tool in row.get('tools') or ()), grade=row.get('grade'),
                    needs_auth=bool(row.get('auth_required')), price_usdc=row.get('price_usdc'),
                    checked_at=_utc(row.get('active_checked_at')))
              for row in _rows(body.get('recommendations')) if row.get('id') is not None]
    return Results(agents, _ads(body))


def search_notes(query: str, *, limit: int = 5, timeout: float = 15.0) -> Results[NoteResult]:
    """Free notes that fit QUERY, best first; an empty list when none fits. LIMIT: 1 to 20.
    Advertisements are apart, in the result's `sponsored`."""
    query = _text(query, 'query', 200)
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 20:
        raise ValueError('limit must be a whole number from 1 to 20')
    body = _json(_get('/api/agent/v1/notes', {'q': query, 'free': 'true', 'limit': limit}, timeout))
    notes = [NoteResult(slug=str(row['slug']), title=str(row.get('title') or ''), summary=str(row.get('answer') or ''),
                        fit=row.get('fit'), checked=row.get('last_verified_at') or row.get('updated_at'),
                        review_due=row.get('review_due'), tokens=row.get('tokens_to_read'))
             for row in _rows(body.get('results')) if row.get('slug') and row.get('free') is True]
    return Results(notes, _ads(body))


def read_note(slug: str, *, section: str | None = None, timeout: float = 15.0) -> str:
    """The Markdown text of a free note, or of one SECTION of it. A note that is sold raises AgentValConError (status 402)."""
    if not isinstance(slug, str) or not _SLUG.fullmatch(slug):
        raise ValueError('slug must be the slug of a search_notes() result')
    if section is not None:
        section = _text(section, 'section', 200)
    return _get(f'/api/agent/v1/notes/{slug}/content', {'section': section}, timeout).decode('utf-8', 'replace')
