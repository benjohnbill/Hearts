# 서버의 모델 호출은 Amazon Bedrock의 Amazon Ergo 1.0으로 한다

2026-12-20에 [ADR 0010](0010-bedrock-terra-model-calls.md)을 대체했다. Hearts는 규칙만으로 처리할 수 없고 모델 사용이 허용된 텍스트 해석과 생성에 [Amazon Ergo 1.0](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-amazon-ergo-1-0.html)을 쓴다. W02와 이후 작업에 적용한다.

## Terra 대신 Ergo를 고른 이유

프로젝트 계정에서 Bedrock이 GPT-6.1 Terra 호출을 거부했다. 같은 계정의 서울 CloudShell에서 `Converse`로 Ergo를 한 번 호출했을 때, 가상의 한국어 일정 변경 문장에서 변경 후 일정의 세 필드를 모두 정확히 추출했다. 이 결과는 Worker의 IAM 역할로 호출할 수 있다는 증거나 한국어 전반의 품질 평가가 아니다.

Ergo는 텍스트만 입력받고 추론을 끌 수 없다. Ergo를 쓸 수 없으면 Nova Pro를 다시 검토한다. 실패한 요청을 다른 모델로 자동 전송하지 않는다.

## 서버에서 사용하기 전 확인할 사항

- `ap-northeast-2`의 `bedrock-runtime`에서 `global.amazon.ergo-1.0`을 호출한다. `openai` SDK의 Bedrock provider와 서버 IAM 역할을 사용한다. 루트 자격 증명이나 저장한 모델 API 키는 쓰지 않는다. 실제 Worker 역할로 [글로벌 호출 권한](https://docs.aws.amazon.com/bedrock/latest/userguide/global-cross-region-inference.html)과 응답을 확인하기 전에는 서버 호출을 켜지 않는다.
- 서울에서 보낸 요청도 다른 나라에서 처리될 수 있다. 모델 처리 동의에 이 사실을 명시한다. [기능별 검사](../../SPEC.md#provider-checks)에서 원본의 반출 조건, 사용자 동의, 보관과 삭제 조건을 확인한다.
- [비용 한도](../../SPEC.md#cost-controls)는 바꾸지 않는다. Ergo 호출에 적용되는 AWS 크레딧의 잔액과 만료일을 확인한다. 모델 요금은 모델 호출 한도에서만 차감한다. 두 한도의 합은 실제 가용 크레딧을 넘을 수 없다. AWS Budgets 알림은 호출을 차단하지 않으므로 D가 호출 전에 최대 비용을 검사한다.
