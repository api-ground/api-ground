# 자판기 봇 호스트 (VendingBotHost)

`mickievely/discord-vending-bot` 를 **윈도우 실행 파일 하나**로 쓸 수 있게 감싼 데스크톱 앱입니다.
토큰을 넣고 `시작`만 누르면 디스코드 봇과 웹 관리자 패널(aiohttp, 기본 8765)이 함께 뜨고,
실행 로그를 실시간으로 보면서 중지·재시작·백업까지 할 수 있습니다.

```
dist/VendingBotHost.exe      (약 30~45MB, 단일 파일)
├─ 더블클릭 → 데스크톱 창
└─ --selftest → 번들 자체 점검
```

## 기능

**제어 탭**

- 실행 상태 표시(실행 중 / 중지 / 재시작 대기 / 오류)와 가동 시간
- 봇 토큰: 마스킹 입력, 보기 토글, **토큰 확인**(Discord `/users/@me` + 서버 확인), DPAPI 암호화 저장
- 서버(Guild) ID 확인 및 봇 초대 링크 생성
- 웹 관리자 ID / 비밀번호(첫 실행 시 14자리 자동 생성, 재생성·복사), 포트, **LAN 접속 토글**(`0.0.0.0` ↔ `127.0.0.1`)
- 시작 / 중지 / 재시작, **오류 시 자동 재시작**(지수 백오프, 토큰 오류는 재시도하지 않음)
- 데이터 ZIP 백업 / 복원(복원 전 자동 안전 백업), 데이터·백업 폴더 열기
- NOWPayments 코인 자동 충전 설정(접이식 카드)

**로그 탭**

- stdout/stderr/`logging` 을 모두 잡는 실시간 콘솔(색상 구분)
- 레벨 필터(전체/정보/경고/오류), 키워드 검색, 자동 스크롤
- 복사, 파일로 저장, 지우기

**정보 탭**

- 버전·파이썬·OS·설정/데이터/로그 경로, 폴더 바로 열기
- 처음 설정 3단계 안내(Developer Portal, Message Content Intent, 초대)

## 빠른 시작

1. `VendingBotHost.exe` 를 원하는 폴더(예: `D:\VendingBot`)에 두고 실행합니다.
2. [Discord Developer Portal](https://discord.com/developers/applications) → New Application → **Bot** → `Reset Token` 으로 토큰을 복사해 붙여 넣습니다.
3. 같은 화면의 **Privileged Gateway Intents → MESSAGE CONTENT INTENT** 를 켭니다. (입금 알림 자동 확인에 필요)
4. OAuth2 → URL Generator 에서 `bot`, `applications.commands` 를 선택해 봇을 서버에 초대하고, 서버 ID를 넣습니다.
5. `토큰 확인` → 초록색이면 `시작`. 웹 패널은 `패널 열기` 로 접속합니다. (ID/PW 는 앱에 표시된 값)

## 파일 위치 (portable)

| 항목 | 위치 |
| --- | --- |
| 설정 | exe 옆 `host.json` (쓰기 불가 폴더면 `%APPDATA%\VendingBotHost\host.json`) |
| 봇 데이터 | exe 옆 `data\servers\<서버ID>\server.db` |
| 세션 로그 | exe 옆 `logs\run-*.log` (최근 25개 유지) |
| 백업 | exe 옆 `backups\vendingbot-data-*.zip` |

폴더를 통째로 다른 PC나 USB로 옮겨도 그대로 동작합니다. `host.json` 은 토큰이 DPAPI로
암호화되어 있어 **다른 윈도우 계정/다른 PC에서는 복호화되지 않습니다**(그 경우 토큰만 다시 입력).

## 빌드

### GitHub Actions (권장)

`.github/workflows/build-exe.yml` 이 `windows-latest` 에서 Python 3.12 로
테스트 → PyInstaller 빌드 → PE 헤더/크기 검증 → `--selftest` 실행 → 아티팩트 업로드까지 수행합니다.

트리거: `main` / `temp/**` 브랜치 push, `main` 대상 PR, 수동 실행(`workflow_dispatch`).
결과물: Actions 실행 화면의 `VendingBotHost-windows-x64` 아티팩트.

### 로컬(윈도우)

```powershell
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt
python build\build.py
```

산출물: `dist\VendingBotHost.exe`. 아이콘을 바꾸려면 `python build\make_icon.py`(순수 파이썬, 의존성 없음).

### 소스로 실행 (개발용)

```powershell
pip install -r requirements-dev.txt
python app.py                      # GUI
python app.py --selftest --gui     # 번들/GUI 자체 점검
```

## 구조

```
app.py                       진입점: GUI / --bot-worker / --selftest
host/
  paths.py                   exe 기준 경로, _MEIPASS, 쓰기 가능 폴더 판정
  settings.py                host.json (원자적 저장, 손상 시 보존, 14자리 비밀번호 생성)
  secrets_store.py           토큰 DPAPI 봉인(윈도우) / Base64 폴백
  logs.py                    로그 버스, 레벨 분류, 파일 테일링
  protocol.py                워커 ↔ GUI 마커 프로토콜
  worker.py                  봇을 실제로 띄우는 자식 프로세스
  process.py                 시작/중지/재시작/자동 재시작, 포트 점검
  tokencheck.py              Discord 토큰·서버 검증, 초대 링크
  backup.py                  데이터 ZIP 백업/복원
  selftest.py                번들 자체 점검(웹 자산·스키마·DB·백업)
  singleinstance.py          중복 실행 방지
  gui/                       CustomTkinter UI (제어 / 로그 / 정보)
runtime/                     원본 봇 코드 (bot.py, web_panel.py, db, services, ui, web)
build/                       PyInstaller spec, 빌드 스크립트, 아이콘 생성기
tests/                       단위·GUI·프로세스 종단 테스트 (40개)
```

### 설계 메모

- **GUI 프로세스는 봇을 import 하지 않습니다.** `--bot-worker` 자식 프로세스가 봇과 웹 패널을
  호스팅하므로 봇이 죽어도 창은 살아 있고, `중지`는 실제 프로세스 종료입니다.
- **통신은 파일 기반**(세션 로그 파일 + 중지 파일)입니다. PyInstaller `--windowed` 실행 파일은
  `sys.stdout` 이 `None` 이 될 수 있어 파이프 상속이 믿을 수 없기 때문입니다.
- 환경 변수(`DISCORD_TOKEN`, `WEB_PANEL_PORT`, `DATA_DIR` …)는 **봇 import 전에** 채워지고,
  번들에서는 `web/`, `db/schema_server.sql` 이 `_MEIPASS` 에서 그대로 읽힙니다.
- 로그 마커(`\x1eHOST\x1e{json}`)로 로그인 완료·웹 패널 주소·로그인 실패를 GUI 에 알립니다.

## 테스트

```bash
python -m pytest -q tests        # 40개
```

- `test_core.py` 설정/로그/백업/토큰검증/포트/경로
- `test_gui.py` Tk 스텁으로 창 구성·상태 전환·로그 필터·저장·종료 검증
- `test_gui_api.py` 설치된 customtkinter 소스를 파싱해 모든 위젯 인자가 실제 API 와 맞는지 검증
- `test_worker.py` 가짜 워커로 정상/크래시/자동재시작/정상종료, 실제 워커로 잘못된 토큰 종료코드 검증

## 문제 해결

| 증상 | 확인 |
| --- | --- |
| `시작` 시 "포트가 이미 사용 중" | 다른 봇/프로그램이 8765를 쓰고 있습니다. 포트를 바꾸거나 종료하세요. |
| 로그에 `LoginFailure` | 토큰이 틀렸거나 재설정되었습니다. `토큰 확인` → Developer Portal 에서 재발급. |
| 로그에 `DISCORD_GUILD_ID` 오류 | 서버 ID가 비어 있습니다. |
| 봇은 켜졌는데 슬래시 명령이 안 보임 | 명령 동기화에 최대 1시간, 또는 봇 재초대 시 `applications.commands` 권한 확인. |
| 웹 패널이 안 열림 | 실행 중인지, 포트/LAN 설정이 맞는지 확인. 다른 기기에서 열려면 LAN 토글 + 방화벽 허용. |
| 입금 자동 확인이 안 됨 | Message Content Intent, Pushbullet 토큰/채널 설정 확인. |
| 창이 안 뜨고 바로 종료 | exe 옆 `logs\crash-*.log` 확인. |

## 라이선스

원본 봇과 동일한 라이선스를 따릅니다. `LICENSE` 참고.
