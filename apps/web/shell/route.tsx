import {useEffect, useState} from 'react';
import type {Route} from '../router';
import {Comparison} from './decisions';
import {approval, progress, type ApprovalRecord, type Progress} from './client';

const labels = {
  running: '진행 중', waiting: '대기 중', pending: '확인 중', partial: '일부 완료',
  stopped: '중지됨', failed: '실패', not_applied: '미반영', succeeded: '완료',
};

function Approval({item}: {item: Progress}) {
  const [record, setRecord] = useState<ApprovalRecord>();
  const [error, setError] = useState('');
  return <>
    <button onClick={async () => {
      setRecord(undefined);
      setError('');
      try {
        setRecord(await approval(item.task_id, item.step_id));
      } catch (error) {
        setError(error instanceof Error ? error.message : '승인 내역을 확인할 수 없어요.');
      }
    }}>승인 내역 확인</button>
    {error && <p role="alert">{error}</p>}
    {record && <>
      <Comparison item={record} approved />
      <dl>
        <dt>승인 시각</dt><dd>{new Date(record.approved_at).toLocaleString('ko-KR')}</dd>
        <dt>유효 기한</dt><dd>{new Date(record.expires_at).toLocaleString('ko-KR')}</dd>
      </dl>
    </>}
  </>;
}

function Status() {
  const params = new URLSearchParams(location.search);
  const task = params.get('task');
  const step = params.get('step');
  const [item, setItem] = useState<Progress>();
  const [error, setError] = useState('');
  useEffect(() => {
    if (task && step) progress(task, step).then(setItem, reason => setError(reason.message));
  }, [task, step]);
  return <section className="status">
    <h1>진행 상황</h1>
    {error ? <p role="alert">{error}</p> : item ? <>
      <h2>{labels[item.state]}</h2>
      <dl>
        <dt>마지막 단계</dt><dd>{item.checkpoint}</dd>
        {item.wait_reason && <><dt>대기 이유</dt><dd>{item.wait_reason}</dd></>}
        {item.next_check && <><dt>다음 확인</dt><dd>{new Date(item.next_check).toLocaleString('ko-KR', {
          month: 'long', day: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false,
        })}</dd></>}
      </dl>
      <Approval item={item} />
    </> : <p role="status">{task && step ? '확인 중…' : '확인할 일의 링크를 열어 주세요.'}</p>}
  </section>;
}

export default {label: '진행 상황', Page: Status} satisfies Route;
