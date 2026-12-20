import {useEffect, useLayoutEffect, useRef, useState} from 'react';
import {correctEnd, proposal, type Proposal} from './client';

const ids = [...new Set(new URLSearchParams(location.search).getAll('proposal'))];
const title = (item: Proposal) => item.change.effects.join(' · ') || '일정 변경';

function Interval({label, start, end, zone}: {
  label: string; start: string; end: string | null; zone: string;
}) {
  const day = new Intl.DateTimeFormat('ko-KR', {timeZone: zone, dateStyle: 'long'});
  const time = new Intl.DateTimeFormat('ko-KR', {timeZone: zone, hour: '2-digit', minute: '2-digit', hour12: false});
  const first = new Date(start);
  const last = end && new Date(end);
  return <div><span>{label}</span>
    <strong>{time.format(first)} – {last ? time.format(last) : '미정'}</strong>
    <small>{day.format(first)}{last && day.format(first) !== day.format(last) && ' – ' + day.format(last)}</small>
  </div>;
}

export function Comparison({item, approved = false}: {item: Pick<Proposal, 'change' | 'evidence'>; approved?: boolean}) {
  const {change} = item;
  return <>
    <div className="compare">
      <Interval label={approved ? '승인 전' : '현재 일정'} {...change.before} zone={change.time_zone} />
      <Interval label={approved ? '승인한 값' : '변경안'} {...change.after} zone={change.time_zone} />
    </div>
    <h3>근거와 대상</h3>
    <dl>
      <dt>원본</dt><dd>{item.evidence.map(source => source.source_ref + ' · v' + source.source_revision).join(' / ')}</dd>
      <dt>계정</dt><dd>{change.account_id}</dd>
      <dt>{approved ? '승인 대상' : '변경 대상'}</dt><dd>{change.target} · {change.time_zone}</dd>
    </dl>
  </>;
}

function Correction({item}: {item: Proposal}) {
  const [sending, setSending] = useState(false);
  const [error, setError] = useState('');
  const [received, setReceived] = useState(false);
  const {start} = item.change.after;

  if (received) return <p role="status">수정 요청을 받았어요. 새 변경안을 확인한 뒤 다시 승인해 주세요.</p>;
  return <form onSubmit={async event => {
    event.preventDefault();
    const local = new FormData(event.currentTarget).get('end') as string;
    if (typeof Temporal === 'undefined') {
      setError('이 브라우저에서는 일정 시간대를 확인할 수 없어요.');
      return;
    }
    let end: string;
    try {
      end = Temporal.PlainDateTime.from(local)
        .toZonedDateTime(item.change.time_zone, {disambiguation: 'reject'})
        .toString({timeZoneName: 'never', smallestUnit: 'second'});
    } catch (error) {
      if (!(error instanceof RangeError)) throw error;
      setError('이 시간대에 존재하지 않거나 두 번 오는 시각이에요. 다른 시각을 입력해 주세요.');
      return;
    }
    if (Date.parse(end) <= Date.parse(start)) {
      setError('시작 시각보다 늦은 종료 시각을 입력해 주세요.');
      return;
    }
    setSending(true);
    try {
      await correctEnd(item, end);
      setReceived(true);
    } catch (error) {
      setError(error instanceof Error ? error.message : '접수 여부를 확인할 수 없어요.');
    } finally {
      setSending(false);
    }
  }}>
    <label htmlFor="end">{item.questions?.[0]} <span>{item.change.time_zone}</span></label>
    <input required id="end" name="end" type="datetime-local" disabled={sending} />
    <button disabled={sending}>수정 요청</button>
    {error && <p role="alert">{error}</p>}
  </form>;
}

function Detail({item, back}: {item: Proposal; back: () => void}) {
  const {change} = item;
  const {amount, unit} = change.cost;
  return <section aria-labelledby="title" className="detail">
    <button type="button" className="back" onClick={back}>목록으로</button>
    <h2 id="title" tabIndex={-1}>{title(item)}</h2>
    <p>{item.reason}</p>
    <Comparison item={item} />
    <h3>승인 조건</h3>
    <dl>
      <dt>비용</dt><dd>{amount.toLocaleString('ko-KR')}{unit === 'KRW' ? '원' : ' ' + unit}</dd>
      <dt>영향</dt><dd>{[...change.recipients, ...(item.limits ?? []), change.reversible ? '되돌릴 수 있음' : '되돌릴 수 없음'].join(' · ')}</dd>
    </dl>
    {item.missing_permissions?.map(permission => <p className="permission" key={permission}>
      {permission === 'calendar.write' ? '일정 쓰기 권한이 필요해요.' : '필요한 권한: ' + permission}
    </p>)}
    {change.after.end === null && item.questions?.length === 1
      ? <Correction key={item.proposal_id + ':' + item.proposal_revision} item={item} />
      : item.questions?.map(question => <p key={question}>{question}</p>)}
  </section>;
}

export function Decisions() {
  const [items, setItems] = useState<Record<string, Proposal | string>>({});
  const [selected, select] = useState(ids[0]);
  const [opened, setOpened] = useState(false);
  const row = useRef<HTMLElement | null>(null);
  function captureRow(element: HTMLElement | null) {
    row.current = element;
  }
  const focus = useRef(false);
  function refresh(id: string) {
    const save = (result: Proposal | string) => setItems(previous => ({...previous, [id]: result}));
    proposal(id).then(save, error => save(error.message));
  }
  useEffect(() => ids.forEach(refresh), []);
  const current = items[selected];
  const detail = opened && current && typeof current !== 'string';
  useLayoutEffect(() => {
    if (!focus.current || !current) return;
    focus.current = false;
    if (detail) document.getElementById('title')?.focus();
    else row.current?.focus();
  }, [detail, current]);
  return <div className={detail ? 'decisions opened' : 'decisions'}>
    <section className="list" aria-label="결정 목록">
      <h1>결정할 일</h1>
      {!ids.length && <p>검토할 항목의 링크를 열어 주세요.</p>}
      {ids.map(id => {
        const item = items[id];
        const ref = selected === id ? captureRow : undefined;
        if (typeof item === 'string') return <p role="alert" key={id} ref={ref} tabIndex={-1}>{item}</p>;
        if (!item) return <p key={id} role="status">확인 중…</p>;
        return <button key={id} ref={ref} aria-current={selected === id} onClick={() => {
          focus.current = true;
          select(id);
          setOpened(true);
          setItems(previous => {
            const next = {...previous};
            delete next[id];
            return next;
          });
          refresh(id);
        }}>
          <span>{item.agent_id} · {item.status}</span><strong>{title(item)}</strong>
        </button>;
      })}
    </section>
    {current && typeof current !== 'string' && <Detail item={current} back={() => {
      focus.current = true;
      setOpened(false);
    }} />}
  </div>;
}
