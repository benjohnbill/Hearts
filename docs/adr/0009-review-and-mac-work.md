# 검토는 reviewer agent가, 통합은 사람이 하고, Mac이 필요한 일은 Mac을 가진 팀원이 한다

SPEC의 작업 배정 원칙 2번은 작업마다 사람 검토자를 두라고 한다. 이 결정은 그 원칙을 바꾼다. Issue마다 구현한 agent와 다른 reviewer agent가 결과를 검토한다. agent는 검토를 통과한 작업을 의존 순서대로 integration branch에 merge한다. benjohnbill이 통합을 맡아 화면과 증거를 확인하고, integration branch를 main에 merge한 뒤 Issue를 닫는다. 다음 작업을 고를 때 agent는 integration branch에 merge된 Issue를 끝난 것으로 본다. 사용자가 2026-12-20에 이렇게 정했다.

Mac이나 iPhone이 꼭 있어야 하는 일은 Mac을 가진 팀원 두 명이 한다. N01(#6)과 실기기 증거 V03(#104), V05(#108), V06(#72), V24(#110)가 여기에 해당한다. N01 담당은 아직 정하지 않았다. K01이 끝나면 N02를 바로 시작하고, N01은 담당 팀원이 준비되면 시작한다. 구현 계획에는 두 작업을 같이 시작하라는 규칙이 있었지만, 이 결정으로 N02는 N01을 기다리지 않는다. 나머지 iOS와 macOS 작업(N04, D01, D08, D11, B09, B11)은 Linux에서 코드를 쓰고, N01과 N04가 만드는 GitHub Actions macOS workflow로 빌드하고 시험한다. merge 전에 Mac을 가진 팀원이 화면과 VoiceOver를 한 번 확인한다.

benjohnbill의 PC는 WSL이라 Xcode를 실행할 수 없다. public 저장소는 GitHub Actions의 macOS runner를 무료로 쓸 수 있다.
