# PSA Discord 문의 봇

지정한 Discord 서버의 텍스트 채널 하나에서 한국어 문의를 받고, 운영 합팩 자료로 답변한다.
버그 의심 건은 SQLite에 PSA-0001 형식으로 접수하며, 운영자가 남긴 처리 결과를 같은 채널에 알린다.
일반 대화 문의 방식이므로 Developer Portal에서 **Message Content Intent**가 필요하다.

## 권한과 동작

- 서버 ID + 채널 ID를 AI 호출·내용 읽기·저장 전에 비교한다. DM, 다른 채널, 하위 스레드,
  다른 봇과 웹훅은 처리하지 않는다. Discord 역할도 해당 채널에만 View/Send/Read History를 허용한다.
- 게임 서버 명령, SSH, RCON, 아이템/포켓몬 지급, 순간이동, 인벤토리 수정 도구는 없다.
  공식 Codex CLI 0.164.0을 ChatGPT 구독 로그인으로 호출한다. API 키 인증과 다른 공급자로의 자동 전환은 없다.
  셸·브라우저·앱·플러그인·하위 에이전트·웹 검색을 비활성화하고 읽기 전용 샌드박스를 사용한다.
  도구 호출이 응답에 나타나면 답변을 거부하며, JSON 스키마로 검증한 답변/분류 데이터만 소비한다.
- 배포 서비스는 별도 Linux 계정으로 실행하고 `/home` 접근을 차단한다. Minecraft 프로세스와
  별도 서비스다. 야간 작업은 운영자가 제어하는 Codex 작업이며 Discord 봇에 개발 권한을 주지 않는다.
- 사용자 보고만으로 확정 버그라 하지 않는다. `suspected_bug`는 재현/조사 대기다.
- 버그가 아닌 질문에도 정상 진행 방법을 안내한다. 근거 없는 레시피는 확인 질문으로 바꾼다.
- 모델 답변의 링크는 제공 자료의 URL과 대조하며 출처 없는 링크가 있으면 게시하지 않는다.
- 같은 스냅샷의 **정확히 같은 제목**만 중복 접수한다. 유사한 제목은 야간 조사에서 비교한다.
- 유저별 최근 6시간/4건의 자기 문의만 이어받는다. 일반 문의 기록은 다음 문의 처리 시 7일 경과분을 정리한다.
  본인의 열린 티켓 답변/운영자 통지에 Discord 답장으로 추가 정보를 보내면 시간 제한 없이
  기존 티켓에 연결하고 최신 운영자 질문을 문맥에 포함한다. 다른 사람의 티켓에는 자동 연결하지 않는다.
  티켓에 연결된 문의는 보존한다. `/새문의` 명령이나 첨부 이미지 분석은 아직 제공하지 않는다.
- 입력 3,000자, 기본 동시 2건, 유저당 20초 간격, 한국 날짜 기준 하루 200건이다.
  각 문의는 로컬 검색과 Codex 추론 1회이며 일시적인 시간 초과에는 1회 재시도한다.
  ChatGPT 구독의 Codex 사용 한도를 사용한다. 한도/인증 오류 시 실패로 보관하며 유료 API로 전환하지 않는다.
- 전송 대기 답변은 DB에 저장하고 재시작 후 재전송한다. Discord 전송 성공 직후 DB 기록 전에
  프로세스가 종료되면 동일 답변이 중복될 수 있다. 티켓은 메시지 ID로 중복 생성하지 않는다.
- 처리 중 재시작하거나 응답 시간이 초과된 문의는 실패 안내를 전송 대기열에 넣는다. 자동으로 재처리하지 않으며
  신고자가 그 안내에 `재시도`라고 답장하면 저장된 원문으로 다시 처리한다. 서비스 인스턴스는 하나만 실행한다.
- API 오류 시 접수 완료로 표시하지 않는다. 실행 로그에 질문/예외 본문/토큰은 기록하지 않는다.

## 자료 구성

`snapshot` 명령은 운영자가 실행한다. `kubejs` 레시피/데이터/클라이언트 표시 코드, FTB Quests, 게임 안내서와
관리자가 작성한 조사 메모를 청크와 출처로 저장하고, 모드 JAR의 SHA256을 배포 식별자로 기록한다.
월드, 플레이어 데이터, 서버 로그, `server.properties`, 임의 설정 파일은 읽지 않는다.
이 자료는 **정적 합팩 스냅샷**이다. 현재 NPC 좌표나 실시간 서버 장애를 확인한 것으로 답하지 않는다.
기본 모드 JAR 안에만 있는 자료, 일부 동적 동작은 검색 대상이 아니다. 그런 문의는 확인 질문 또는
조사 티켓으로 남기고 야간 담당자가 실제 로그/코드를 조사한다. 합팩 변경 후 다시 추출하고 봇을 재시작한다.

```sh
uv sync --frozen
uv run psa-support snapshot --server /path/to/active/server --notes knowledge --output state/knowledge.json
cp config.example.json config.json
# config.json: 서버/채널 ID, 모델과 파일 경로를 설정한다.
# DISCORD_BOT_TOKEN만 비공개 환경변수로 제공하고 봇 전용 Codex 로그인을 완료한다.
uv run psa-support --config config.json check
uv run psa-support --config config.json run
```

운영 문의 모델은 `gpt-6.1-sol`이며 reasoning effort는 `medium`이다.
답변 실행은 환경변수를 허용 목록으로 새로 만들어 Discord 토큰, API 키, SSH 에이전트를 전달하지 않는다.
인증은 봇 전용 `codex_home`에 보관하며 개인 Codex 설정·프로젝트 지침을 답변에 로드하지 않는다.
`config.json`, `.env`, `state/`, 인증 캐시, DB와 실제 서버 스냅샷은 Git에 넣지 않는다.

## N100 설치

`deploy/install.sh`는 봇 코드, 고정 의존성, 서비스 정의를 설치하고 `/opt/psa-support/bin`과
봇 전용 인증 디렉터리 `/var/lib/psa-support/codex-auth`를 준비한다. 공식 Linux x64 릴리스의
Codex CLI 0.164.0과 같은 릴리스의 `codex-code-mode-host`를 SHA-256으로 검증해 설치한다.
일부 모델은 코드 모드 기반 전송에 호스트가 필요하다. 설치 후 서비스 시작과 활성화는 운영자가 진행한다.
루트로 기존 설치를 교체하기 전에 실행 중인 서비스는 중지해야 한다. 게임 서버는 건드리지 않는다.
설정 `/etc/psa-support.json`의 database는 `/var/lib/psa-support/support.db`, knowledge는
`/opt/psa-support/knowledge.json`으로 설정한다. JSON 파일은 root:psa-support 0640이다.
관리자가 생성한 스냅샷을 `/opt/psa-support/knowledge.json`에 root:psa-support 0640으로 설치한다.
환경 파일에 `DISCORD_BOT_TOKEN=...`만 넣고 root:root 0600으로 저장한다.
설치 후 `psa-support` 계정으로 기기 코드 로그인을 완료한다. 인증 캐시를 채팅·Git·리뷰 자료에 넣지 않는다.

```sh
sudo -u psa-support env -i PATH=/usr/bin:/bin HOME=/var/lib/psa-support/codex-auth \
  CODEX_HOME=/var/lib/psa-support/codex-auth /opt/psa-support/bin/codex login --device-auth
sudo -u psa-support env -i PATH=/usr/bin:/bin HOME=/var/lib/psa-support/codex-auth \
  CODEX_HOME=/var/lib/psa-support/codex-auth /opt/psa-support/bin/codex login status
```

`Logged in using ChatGPT`를 확인한다. Mistral에서 전환할 때는 기존 코드·설정·SQLite DB를
비공개 백업한 뒤 `model`, `codex_bin`, `codex_home`만 변경한다. 채널 ID, 제한,
문의·티켓·재시도 기록과 자료 스냅샷은 유지한다. 봇 서비스만 재시작하고 Minecraft는 재시작하지 않는다.

### 선택 폴백 (OpenAI 호환 엔드포인트)

설정에 `fallback` 블록(`base_url`, `model`, `api_key_env`, `timeout_s`)을 넣으면 Codex 호출이
오류·타임아웃·한도 초과로 실패할 때 한 번만 `<base_url>/chat/completions`로 재시도한다.
키는 설정이 아니라 `api_key_env`가 가리키는 환경 변수(예: `/etc/psa-support.env`의
`PSA_QWEN4_API_KEY`)에서만 읽는다. 블록이 없거나 환경 변수가 비어 있으면 폴백은 꺼지고
기존 동작이 그대로다. 폴백은 자체 `model`을 쓰며 답변 검증(출처·링크·경로 검사)은 동일하게 적용된다.
예시는 `config.example.json`을 본다. 키를 로그·Git·채팅에 남기지 않는다.

Discord 새 전용 봇을 생성하고 초대할 때 Administrator 권한은 주지 않는다.
@everyone 기본 권한이 상속되므로 봇 역할의 권한 0만으로는 채널이 차단되지 않는다.
다른 모든 카테고리/채널에 봇 멤버의 View Channel 거부를 설정하고, 지정 채널만 별도로
View Channel, Send Messages, Read Message History를 허용한다. 새 카테고리/채널 생성 시에도
차단을 확인한다. 코드의 정확한 ID 허용 목록은 Discord 권한 변경과 관계없이 유지된다.
Message Content Intent를 켠다. 서버/채널 ID를 입력한 뒤 운영 서비스와 같은 `psa-support` 계정과
환경 파일로 준비 상태를 확인한다. `check`는 버전, 로그인 또는 작업 디렉터리 검사에 실패하면
종료 코드 1을 반환한다. 작업 디렉터리는 문의 처리 시 생성한다.

자동 배포를 적용한 N100에서는 실행 중인 봇과 같은 릴리스를 검사한다.
봇이 중지됐거나 재시작 대기 중이면 다음 시작에 사용할 검증된 릴리스를 검사한다.

```sh
sudo systemd-run --wait --pipe --collect --uid=psa-support --gid=psa-support \
  --property=WorkingDirectory=/opt/psa-support --property=EnvironmentFile=/etc/psa-support.env \
  /usr/bin/python3 -I -B /usr/local/libexec/psa-support-autodeploy.py operator check
```

자동 배포를 적용하기 전 설치에서는 기존 런처로 확인한다.

```sh
sudo systemd-run --wait --pipe --collect --uid=psa-support --gid=psa-support \
  --property=WorkingDirectory=/opt/psa-support --property=EnvironmentFile=/etc/psa-support.env \
  /opt/psa-support/.venv/bin/psa-support --config /etc/psa-support.json check
```

준비 상태와 실제 채널 확인을 마친 뒤 서비스를 활성화하고 시작한다.

```sh
sudo systemctl enable --now psa-support
sudo systemctl status psa-support --no-pager
```

## 새벽 4시 작업

Codex 앱 자동화에서 매일 **Asia/Seoul 04:00**에 이 대화의 작업을 이어간다.
스케줄 등록은 앱의 automation 도구로 수행하며 서버 crontab을 중복 생성하지 않는다.
Mac의 Codex가 작업을 실행할 수 있는 상태여야 한다. N100 봇은 독립 실행된다.
야간 절차는 `nightly-runbook.md`에 있다. 자동화 등록 전에는 접수 문구의 4시 처리를 활성 서비스로 보장하지 않는다.
검증과 독립 리뷰를 마친 서버 전용 스크립트/설정 수정은 백업 및 접속자 0명 확인 후 반영한다.
클라이언트 배포나 버전 변경/마이그레이션이 필요한 수정은 패치와 배포 계획을 준비해 운영자에게 보고한다.

운영자만 다음 CLI를 실행한다. Discord에는 상태 변경 명령을 노출하지 않는다.

자동 배포를 적용한 N100에서는 실행 중인 봇과 같은 릴리스로 조회하고 갱신한다.
봇이 중지됐거나 재시작 대기 중이면 다음 시작에 사용할 검증된 릴리스를 쓴다.
배포 중이면 끝난 뒤 다시 실행한다. 실행 중인 봇의 릴리스가 현재 포인터와 다르면 일치한 뒤 다시 실행한다.
[자동 배포 운영 절차](deploy/AUTODEPLOY.md)

```sh
sudo -u psa-support /usr/bin/python3 -I -B /usr/local/libexec/psa-support-autodeploy.py operator tickets
# result.json = {"summary":"플레이어에게 공개할 결과", "evidence":"비공개 검증 증거/경로"}
sudo -u psa-support /usr/bin/python3 -I -B /usr/local/libexec/psa-support-autodeploy.py operator update 1 \
  --status needs_information --result-file /var/lib/psa-support/result.json
```

자동 배포를 적용하기 전 설치에서는 기존 런처로 조회하고 갱신한다.

```sh
sudo -u psa-support /opt/psa-support/.venv/bin/psa-support --config /etc/psa-support.json tickets
# result.json = {"summary":"플레이어에게 공개할 결과", "evidence":"비공개 검증 증거/경로"}
sudo -u psa-support /opt/psa-support/.venv/bin/psa-support --config /etc/psa-support.json update 1 \
  --status needs_information --result-file /var/lib/psa-support/result.json
```

`resolved`는 실제 검증 및 필요한 운영 반영을 완료했을 때만 사용한다. 수정안만 준비된 경우 `investigating`으로 유지한다.
결과의 summary만 Discord로 전송하고 evidence는 DB에 보관한다. 봇 토큰이 없으면 시작하지 않으며, 실행 전 CLI 고정 버전과 ChatGPT 로그인을 검사한다. 오류 시 답변 성공으로 처리하지 않는다.
`summary`는 Discord UTF-16 기준 1,400자 이내다. 같은 티켓의 신고자별 원 보고에 답장하고,
그 답장 대상만 알림을 허용한다. `tickets` 출력은 원문·접수 시각·보고자 ID도 포함하며 원문은
신뢰할 수 없는 사용자 자료로 표시한다. 감사 인사나 보상 요청은 열린 티켓을 다시 열지 않는다.
실제 Discord/ChatGPT 연결 전에는 로컬 단위 검증을 운영 성공으로 표현하지 않는다.

## 검증

```sh
uv run python -m unittest discover -s tests -v
```

채널/DM 필터, 잘못된 설정 차단, 재시작 시 티켓/전송 대기 보존, 버전별 중복 접수,
사용자별 문맥 분리, 입력/동시성 제한, 증거 없는 해결 처리 차단, 잘못된 AI 출처 거부를 검증한다.
모의 AI/Discord 테스트는 실제 ChatGPT 응답 품질이나 Discord 수신 검증을 대신하지 않는다.
