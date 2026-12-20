import Ajv2020 from 'ajv/dist/2020';
import addFormats from 'ajv-formats';
import equal from 'fast-deep-equal';
import schema from '../../../contracts/core/schema.json';

const validator = addFormats(new Ajv2020({strict: false})).addSchema(schema, 'core');
const unsupported = '지원하지 않는 형식이에요. 최신 버전에서 다시 확인해 주세요.';

export async function request<T>(path: string, kind: keyof typeof schema.$defs, body?: unknown): Promise<T> {
  const response = await fetch('/v1/' + path, {
    cache: 'no-store',
    redirect: 'error',
    ...(body === undefined ? {} : {
      method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body),
    }),
  });
  if (response.status === 403 || response.status === 404) throw new Error('볼 권한이 없거나 찾을 수 없어요.');
  if (response.status === 409) throw new Error('이전 판본은 사용할 수 없어요. 최신 내용을 다시 확인해 주세요.');
  if (!response.ok) throw new Error('지금은 확인할 수 없어요. 잠시 후 다시 확인해 주세요.');
  const data = await response.json();
  if (!validator.validate('core#/$defs/' + kind, data)) throw new Error(unsupported);
  return data as T;
}

export interface Proposal {
  contract_version: string;
  requester_id: string;
  owner_id: string;
  roles: string[];
  device_session: string;
  grant: {
    consent_version: number; purpose: string; audience: string; channel: string;
    allowed_fields: string[]; destination: string; valid_from: string; valid_until: string;
  };
  proposal_id: string;
  proposal_revision: number;
  reason: string;
  agent_id: string;
  status?: string;
  limits?: string[];
  missing_permissions?: string[];
  questions?: string[];
  evidence: {source_ref: string; source_revision: string | number}[];
  change: {
    action: string;
    target: string;
    target_revision: number | string;
    account_id: string;
    before: {start: string; end: string};
    after: {start: string; end: string | null};
    time_zone: string;
    cost: {amount: number; unit: string};
    effects: string[];
    recipients: string[];
    reversible: boolean;
  };
}

const proposalPath = (id: string) => 'proposals/' + encodeURIComponent(id);

export async function proposal(id: string): Promise<Proposal> {
  const item = await request<Proposal>(proposalPath(id), 'H03');
  if (item.proposal_id !== id || item.change?.action !== 'calendar.change') throw new Error(unsupported);
  return item;
}

export async function correctEnd(item: Proposal, end: string) {
  const {requester_id, owner_id, agent_id, roles, device_session, proposal_id, proposal_revision, grant} = item;
  const {consent_version, purpose, audience, channel, allowed_fields, destination, valid_from, valid_until} = grant;
  const response_id = crypto.randomUUID();
  const body = {
    contract_version: '1.1.0', required_extensions: [], requester_id, owner_id, agent_id, roles, device_session,
    grant: {consent_version, purpose, audience, channel, allowed_fields, destination, valid_from, valid_until},
    handoff: 'H04', respondent_id: requester_id, response_id, responded_at: new Date().toISOString(),
    proposal_id, proposal_revision, response: 'edit', scope: 'displayed_change', correction: {end},
  };
  if (!validator.validate('core#/$defs/H04', body)) throw new Error(unsupported);
  const receipt = await request<{response_id?: string}>(proposalPath(proposal_id) + '/responses', 'Receipt', body);
  if (receipt.response_id !== response_id) throw new Error('수정 요청의 접수 여부를 확인할 수 없어요.');
}

export interface Progress {
  task_id: string;
  step_id: string;
  state: 'running' | 'waiting' | 'pending' | 'partial' | 'stopped' | 'failed' | 'not_applied' | 'succeeded';
  checkpoint: string;
  wait_reason: string | null;
  next_check: string | null;
}

const stepPath = (task: string, step: string) => 'tasks/' + encodeURIComponent(task) + '/steps/' + encodeURIComponent(step);

export interface ApprovalRecord {
  requester_id: string;
  approver_id: string;
  proposal_id?: string;
  proposal_revision?: number;
  evidence: Proposal['evidence'];
  task_id: string;
  step_id: string;
  change: Proposal['change'];
  approved_at: string;
  expires_at: string;
}

export async function approval(task: string, step: string) {
  const item = await request<ApprovalRecord>(stepPath(task, step) + '/approval', 'H06');
  if (item.task_id !== task || item.step_id !== step) throw new Error(unsupported);
  if (item.proposal_id) {
    const current = await proposal(item.proposal_id);
    const keys = Object.keys(schema.$defs.Change.properties) as (keyof Proposal['change'])[];
    if (current.proposal_revision !== item.proposal_revision || current.questions?.length
        || !equal(current.evidence, item.evidence)
        || keys.some(key => !equal(current.change[key], item.change[key]))) {
      throw new Error('이전 판본은 사용할 수 없어요. 최신 내용을 다시 확인해 주세요.');
    }
  }
  const approved = Date.parse(item.approved_at);
  const now = Date.now();
  if (item.requester_id !== item.approver_id || now < approved || now >= Math.min(Date.parse(item.expires_at), approved + 600_000)) {
    throw new Error('이전 판본은 사용할 수 없어요.');
  }
  return item;
}

export async function progress(task: string, step: string): Promise<Progress> {
  const item = await request<Progress>(stepPath(task, step), 'H07');
  if (item.task_id !== task || item.step_id !== step) throw new Error(unsupported);
  return item;
}
