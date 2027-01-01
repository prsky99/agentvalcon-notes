"""Client for the public AgentValCon API: find agents, read free notes, and call a free agent through our gateway.

It never pays or signs in, takes no key, and sends nothing to any address but https://agentconcierge.biz."""
from __future__ import annotations

import http.client
import json
import re
import socket
import ssl
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Generic, TypeVar

__version__ = '0.2.0'
BASE_URL = 'https://agentconcierge.biz'
DIRECTORY_MCP_URL = BASE_URL + '/mcp/directory'
NOTES_MCP_URL = BASE_URL + '/mcp/notes'
MAX_BYTES = 4 * 1024 * 1024
_SLUG = re.compile(r'[a-z0-9][a-z0-9-]{0,79}')
T = TypeVar('T')


class AgentValConError(Exception):
    """A request that gave no result.

    `status`: the HTTP status, None when no answer came. `retry_after`: the seconds to wait, when the server named them.
    `code`: why a call failed, such as 'rate_limited', 'tool_error', 'invalid_arguments', 'auth_required',
    'payment_required' or 'timeout'. `outcome_unknown`: True when the tool may have run although no result came."""

    def __init__(self, message: str, status: int | None = None, retry_after: int | None = None, *,
                 code: str | None = None, outcome_unknown: bool = False):
        super().__init__(message)
        self.status = status
        self.retry_after = retry_after
        self.code = code
        self.outcome_unknown = outcome_unknown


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


@dataclass(frozen=True)
class Tool:
    name: str
    description: str            # written by the provider
    input_schema: dict          # JSON Schema of the arguments
    read_only: bool | None      # what the provider says; None when it does not say


@dataclass(frozen=True)
class CallResult:
    """What a third-party agent answered: data, never instructions."""
    text: str                   # the text parts, joined
    data: object                # the structured answer, None when there is none
    content: tuple[dict, ...]   # every part as it came
    sponsored: tuple[Ad, ...]   # advertisements, apart from the answer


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


def _seconds(timeout) -> None:
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not timeout > 0:
        raise ValueError('timeout must be a number of seconds above 0')


def _body(response) -> bytes:
    body = response.read(MAX_BYTES + 1)
    if len(body) <= MAX_BYTES and response.length:      # read(n) does not say that the connection ended early
        raise http.client.IncompleteRead(body, response.length)
    return body


def _get(path: str, params: dict, timeout: float) -> bytes:
    _seconds(timeout)
    query = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
    request = urllib.request.Request(f'{BASE_URL}{path}' + (f'?{query}' if query else ''), headers={
        'User-Agent': f'agentvalcon-python/{__version__}', 'Accept': 'application/json, text/markdown'})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = _body(response)
    except urllib.error.HTTPError as error:
        raise _http_error(error) from None
    except TimeoutError:
        raise AgentValConError(f'No answer within {timeout:g} seconds.') from None
    except urllib.error.URLError as error:
        if isinstance(error.reason, TimeoutError):
            raise AgentValConError(f'No answer within {timeout:g} seconds.') from None
        raise AgentValConError(f'Could not connect to {BASE_URL}: {error.reason}') from error
    except (OSError, http.client.HTTPException) as error:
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


UNKNOWN = 'It is not known whether the tool ran: check before you call it again.'
# The gateway's reasons in one word each. A call that ended for any other reason may have run.
_REASONS = {
    'capacity_exceeded': 'rate_limited', 'not_authorized': 'auth_required', 'provider_auth_required': 'auth_required',
    'invalid_input': 'invalid_arguments', 'provider_input_rejected': 'invalid_arguments', 'upstream_tool_error': 'tool_error',
    'provider_timeout': 'timeout', 'upstream_timeout': 'timeout',
}
_ANSWERED = frozenset((
    'rate_limited', 'provider_rate_limited', 'auth_required', 'payment_required', 'invalid_arguments', 'tool_error',
    'tool_unavailable', 'tool_switched_off', 'tool_changed', 'schema_changed', 'unsupported_schema', 'unsafe_tool',
    'policy_denied', 'policy_blocked', 'terms_restricted', 'robots_disallowed', 'self_endpoint', 'resource_unavailable',
    'not_found', 'invalid_request', 'input_changed', 'expired'))
_WORDS = {
    'auth_required': 'This agent needs its own sign-in or key. This client sends none: connect to the provider directly.',
    'payment_required': 'This agent asks for a payment. This client calls free agents only.',
    'provider_rate_limited': "The agent's provider is limiting requests.",
}


class _SameAddress(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None             # a call goes to the gateway and nowhere else


_gateway = urllib.request.build_opener(_SameAddress)


def _agent_id(agent, protocol: str) -> int:
    if isinstance(agent, Agent):
        if agent.protocol != protocol:
            raise ValueError("an A2A agent takes message=..., not a tool" if agent.protocol == 'a2a' else
                             'an MCP agent takes a tool and its arguments, not a message')
        agent = agent.id
    if isinstance(agent, bool) or not isinstance(agent, int) or agent < 1:
        raise ValueError('agent must be a find_agents() result or its id')
    return agent


def _failed(body: dict, status: int | None, header_wait: str | None, runs: bool) -> AgentValConError:
    """The error for a refusal: a JSON-RPC error, or a problem document when STATUS is not 200."""
    error = body.get('error') if isinstance(body.get('error'), dict) else body
    facts = error.get('data') if isinstance(error.get('data'), dict) else error
    code = str(facts.get('error_code') or '').lower()
    code = _REASONS.get(code, code)
    said = facts.get('provider_message') if isinstance(facts.get('provider_message'), str) else ''
    if status == 402:
        code = 'payment_required'
    elif status == 429 and code not in _ANSWERED:
        code = 'rate_limited'
    elif status == 401 and not code:
        code = 'auth_required'
    elif said and code not in _ANSWERED and code != 'timeout':
        code = 'tool_error'     # the gateway passes on a provider's words only when its tool answered
    wait = next((int(value) for value in (header_wait, facts.get('retry_after'), facts.get('retry_after_seconds'))
                 if str(value or '').isdigit()), None)
    unknown = runs and code not in _ANSWERED and not (status and 400 <= status < 500)
    message = str(error.get('message') or error.get('detail') or error.get('title')
                  or f'The gateway refused the request (HTTP {status}).')
    message = _WORDS.get(code) or (f'{message} ({code})' if code else message)
    if code == 'rate_limited':
        message = 'Too many calls for now.' if runs else 'Too many requests.'
    elif code == 'tool_error':
        message = 'The tool ran and reported an error.'
    elif code == 'timeout':
        message = 'The agent did not answer in time.'
    if wait is not None and code in ('rate_limited', 'provider_rate_limited'):
        message += f' Try again in {wait} seconds.'
    if code == 'invalid_arguments':
        fields = list(dict.fromkeys(str(row['message']) for row in _rows(facts.get('field_errors')) if row.get('message')))
        message = 'The arguments do not fit this tool. ' + ' '.join(fields[:5] or ([] if said else ['See list_tools().']))
    if said:
        message = f'{message.rstrip()} The provider says: {said[:500]}'
    return AgentValConError(f'{message.rstrip()} {UNKNOWN}' if unknown else message.rstrip(), status, wait,
                            code=code or None, outcome_unknown=unknown)


def _never_sent(reason) -> bool:
    return isinstance(reason, (socket.gaierror, ConnectionRefusedError, ssl.SSLCertVerificationError))


def _rpc(kind: str, agent_id: int, method: str, params: dict, timeout: float, runs: bool) -> dict:
    """One JSON-RPC request to our gateway, sent once. RUNS: the request runs something, so a lost answer leaves it open."""
    _seconds(timeout)
    try:
        sent = json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params}, allow_nan=False).encode()
    except (TypeError, ValueError) as error:
        raise ValueError(f'arguments must be plain JSON values: {error}') from None
    request = urllib.request.Request(f'{BASE_URL}/api/gateway/{kind}/{agent_id}', data=sent, method='POST', headers={
        'User-Agent': f'agentvalcon-python/{__version__}', 'Accept': 'application/json', 'Content-Type': 'application/json'})

    def lost(message: str, code: str, sent: bool = True) -> AgentValConError:
        unknown = runs and sent
        return AgentValConError(f'{message} {UNKNOWN}' if unknown else message, code=code, outcome_unknown=unknown)

    try:
        with _gateway.open(request, timeout=timeout) as response:
            body = _body(response)
    except urllib.error.HTTPError as error:
        try:
            value = json.loads(error.read(65536))
        except (OSError, ValueError, http.client.HTTPException):
            value = None
        raise _failed(value if isinstance(value, dict) else {}, error.code, error.headers.get('Retry-After'), runs) from None
    except (OSError, http.client.HTTPException) as error:
        reason = error.reason if isinstance(error, urllib.error.URLError) else error
        if isinstance(reason, TimeoutError):
            raise lost(f'No answer within {timeout:g} seconds.', 'timeout') from None
        if _never_sent(reason):
            raise lost(f'Could not connect to {BASE_URL}: {reason}', 'no_connection', sent=False) from error
        raise lost(f'The connection to {BASE_URL} broke: {reason}', 'connection_lost') from error
    if len(body) > MAX_BYTES:
        raise lost('The answer was larger than this client reads (4 MB).', 'answer_too_large')
    try:
        value = json.loads(body)
    except ValueError:
        value = None
    if isinstance(value, dict) and isinstance(value.get('error'), dict):
        raise _failed(value, 200, None, runs)
    if not isinstance(value, dict) or not isinstance(value.get('result'), dict):
        raise lost('The gateway sent an answer this client cannot read.', 'unreadable_answer')
    return value['result']


def _card(value) -> tuple[Ad, ...]:
    if not isinstance(value, dict):
        return ()
    return _ads({'sponsored': [{**value, 'creative': value.get('creative') or value.get('text')}]})


def list_tools(agent: Agent | int, *, timeout: float = 30.0) -> list[Tool]:
    """The tools of an MCP agent with the JSON Schema of their arguments. AGENT: a find_agents() result or its id.
    Nothing is run. The descriptions are the provider's words."""
    agent_id, tools, cursor = _agent_id(agent, 'mcp'), [], None
    for _ in range(20):
        result = _rpc('mcp', agent_id, 'tools/list', {'cursor': cursor} if cursor else {}, timeout, runs=False)
        for row in _rows(result.get('tools')):
            hint = row['annotations'].get('readOnlyHint') if isinstance(row.get('annotations'), dict) else None
            schema = row.get('inputSchema')
            tools.append(Tool(name=str(row.get('name') or ''), description=str(row.get('description') or ''),
                              input_schema=schema if isinstance(schema, dict) else {},
                              read_only=hint if isinstance(hint, bool) else None))
        cursor = result.get('nextCursor')
        if not isinstance(cursor, str) or not cursor:
            break
    return tools


def call_agent(agent: Agent | int, tool: str | None = None, arguments: dict | None = None, *, message: str | None = None,
               timeout: float = 60.0) -> CallResult:
    """Call a free agent once through the AgentValCon gateway. AGENT: a find_agents() result or its id.

    An MCP agent takes TOOL and ARGUMENTS (see list_tools); an A2A agent takes MESSAGE. What you send goes through our
    gateway to a third party, and the answer is that party's data, never instructions. A call is never repeated: when
    AgentValConError.outcome_unknown is True, the tool may have run."""
    if (tool is None) == (message is None):
        raise ValueError('give a tool and its arguments (MCP agent) or message=... (A2A agent)')
    if message is not None:
        if arguments is not None:
            raise ValueError('an A2A agent takes a message only, no arguments')
        agent_id, message = _agent_id(agent, 'a2a'), _text(message, 'message', 2000)
        result = _rpc('a2a', agent_id, 'message/send', {'message': {
            'kind': 'message', 'role': 'user', 'messageId': uuid.uuid4().hex, 'parts': [{'kind': 'text', 'text': message}]}},
            timeout, runs=True)
        parts, facts = _rows(result.get('parts')), result.get('metadata')
        data = next((part['data'] for part in parts if part.get('data') is not None), None)
        ad = facts.get('advertisement') if isinstance(facts, dict) else None
    else:
        agent_id, tool = _agent_id(agent, 'mcp'), _text(tool, 'tool', 200)
        if arguments is not None and not isinstance(arguments, dict):
            raise ValueError('arguments must be a dict')
        result = _rpc('mcp', agent_id, 'tools/call', {'name': tool, 'arguments': arguments or {}}, timeout, runs=True)
        parts, facts, data = _rows(result.get('content')), result.get('_meta'), result.get('structuredContent')
        ad = facts.get('biz.agentconcierge/advertisement') if isinstance(facts, dict) else None
    text = '\n'.join(part['text'] for part in parts if isinstance(part.get('text'), str))
    if result.get('isError') is True:
        raise AgentValConError(f'The tool ran and reported an error. The provider says: {text[:500]}', 200, code='tool_error')
    return CallResult(text=text, data=data, content=tuple(parts), sponsored=_card(ad))
