# 서버의 모델 호출은 Amazon Bedrock의 GPT-6.1 Terra로 한다

Superseded by [ADR 0011](0011-bedrock-ergo-model-calls.md): 서버 모델을 Amazon Ergo 1.0으로 변경했다.

SPEC은 서버가 모델을 부를 때 프로젝트 OpenAI API와 OpenAI 구독 혜택 크레딧을 쓰라고 했다. 이 결정은 그 경로를 바꾼다. AWS 서버의 해석과 생성 호출(W02와 그 뒤 작업)은 Amazon Bedrock의 GPT-6.1 Terra를 쓴다. 사용자가 2026-12-20에 이렇게 정했다.

## 무엇을 쓰는가

- 모델은 [GPT-6.1 Terra](https://docs.aws.amazon.com/bedrock/latest/userguide/model-card-openai-gpt-6-1-terra.html)다. 같은 Terra 계열의 GPT-5.6 Terra보다 입력과 출력 가격이 절반 이하다.
- 서버는 `ap-northeast-2`의 `bedrock-runtime` endpoint에서 Global inference profile `global.openai.gpt-6.1-terra`를 부른다.
- 인증은 서버의 IAM 역할로 한다. 저장해 두는 API 키는 없다. 역할에는 [Global cross-Region inference](https://docs.aws.amazon.com/bedrock/latest/userguide/global-cross-region-inference.html)가 요구하는 세 권한과 계정의 `project/default`에 대한 `bedrock:InvokeModel`을 준다. 루트 계정 자격 증명으로는 부르지 않는다.
- 코드는 `openai` SDK에 Bedrock provider를 붙여 쓴다. 나중에 다른 경로로 바꿀 때는 provider 설정만 바꾼다.

## 왜 바꾸는가

팀이 쓸 수 있는 모델 비용은 AWS 크레딧이다. 사용자는 2026-12-20에 이 크레딧이 Bedrock의 외부 회사 모델 요금에도 적용된다고 확인했다고 알렸다. 일반 [AWS Promotional Credit](https://aws.amazon.com/awscredits/)은 AWS Marketplace 요금에 적용되지 않으므로, 이 확인이 없으면 이 경로를 쓸 수 없다. Bedrock의 OpenAI 모델 요금은 OpenAI에 직접 연결할 때와 [같다](https://developers.openai.com/api/docs/guides/amazon-bedrock#pricing). 서버가 고정 키를 보관하지 않으니 키가 새거나 교체할 일도 없다.

Bedrock에는 OpenAI가 서버에서 대신 실행하는 도구(remote MCP, shell, hosted file search, image generation)가 없다. Hearts는 도구를 자기 서버에서 실행하므로 이 차이는 W02를 막지 않는다.

## 나중에 읽는 사람이 놀랄 수 있는 점

**요청이 한국 밖에서 처리될 수 있다.** 서울 리전은 이 모델을 Global 라우팅으로만 제공한다. 서울 리전 안에서만 처리하는 방식도, 지역 안에서 처리하는 Geo 방식도 없다. 사용자는 Global 라우팅을 받아들이고, 모델 처리 동의 문구에 해외 리전 처리를 적기로 했다. Global 라우팅은 Geo 방식보다 10% 싸다.

**모델 비용 한도는 그대로 따로 센다.** 모델 비용도 AWS 청구서에 나오지만, SPEC의 Cost controls는 모델 호출 한도(USD 60)와 AWS 및 기타 서비스 한도(USD 20)를 계속 나눈다. Bedrock 모델 요금은 모델 호출 한도에서만 센다. AWS 한도에서 또 세지 않는다. 두 한도를 합친 금액은 실제 남은 AWS 크레딧을 넘을 수 없다. 크레딧이 다 떨어지면 요금은 등록한 카드로 나간다. AWS Budgets 알림은 호출을 멈추지 못하므로, 호출 전 한도 검사(D)가 유일한 차단 장치다.

## 아직 확인하지 않은 것

- 실제 IAM 역할로 첫 호출이 성공하는지. 모델 카드에는 Marketplace 상품 ID(`prod-xynumvnbsn34g`)가 있지만, [AWS 안내](https://repost.aws/knowledge-center/bedrock-resolve-marketplace-permission)는 OpenAI 모델에 Marketplace 구독 권한이 필요 없다고 한다. 첫 호출에서 `AccessDeniedException`이 나면 이 권한부터 확인한다.
- Bedrock의 [데이터 보관 설정](https://docs.aws.amazon.com/bedrock/latest/userguide/data-retention.html)과 abuse detection 보관(최대 30일)이 기능별 보관과 삭제 조건에 맞는지.
- 실제 크레딧 잔액과 유효 기간.
