# 변경 기록

[English](CHANGELOG.md)

0.9.21부터 한국어로도 적습니다. 그 전의 기록은 영어판에 있습니다.

## [0.9.27] - 2026-12-29

**자동 모드는 끄면 정말 꺼지고, 세션을 닫거나 되살리기 전에 한 번 더 확인합니다.**

### 고친 것

- `tendr auto off`가 기다리던 확인 작업까지 모두 끝냅니다. 전에는 하나가 남아 세션을 계속 다시 켤 수 있었습니다.
- `auto on`이나 `close --archived --auto 1`이 실패했을 때, 다음 로그인에 저절로 켜지지 않습니다. 전에 실패한 적이 있으면 `tendr auto off`나 `tendr close --archived --auto 0`을 한 번 실행하세요.
- 한 시간이나 30분마다 도는 예약이 있는 세션도, 예약과 예약 사이에 자동으로 업데이트합니다.
- `close --yes`는 기다린 뒤 다시 살펴서, 그사이 예약이나 백그라운드 작업이 생겼으면 닫지 않습니다. herdr 오류가 하나 나도 나머지 세션은 계속 닫습니다.
- `restore --run`은 짧은 id가 여러 대화에 맞으면 실행하지 않고, 같은 대화를 두 번 켜지 않습니다. 따옴표가 든 이름도 온전히 되살리고, 원격 연결을 쓰던 세션만 다시 연결합니다.
- `mobile-app`처럼 `-app`, `-tmux`, `-herdr`로 끝나는 이름이 잘리지 않습니다.
- nvm의 npm으로 설치한 Claude Code에서, 업데이트 알림이 Node 버전을 Claude Code 버전으로 잘못 읽지 않습니다.
- `CLAUDE_CONFIG_DIR`을 쓰면 `new`, `restore`, `restart`가 그 프로필로 Claude를 켭니다.
- 원래 주소로 돌아온 링크도 `reconnect`가 알아보고, `stop self --force`는 백그라운드 셸이 있는 세션도 끝냅니다. `--wait`에 작은 값을 써도 됩니다.
- 앱이 세션을 제대로 열었는데 거절됐다고 알리는 일이 없고, 거절된 두 세션의 할 일이 서로 섞이지 않습니다.

### 업데이트하는 방법

`claude plugin marketplace update clauder` 다음에 `claude plugin update tendr@clauder`를 실행합니다.

## [0.9.26] - 2026-12-29

**메시지가 보류된 까닭은 확실할 때만 말하고, `tendr inbound`가 더 엄격해졌습니다.**

- 세션의 모드를 알 수 없거나 바뀌었을 수 있을 때, 또는 `crossSessionInbound`를 직접 정해 두었을 때는 메시지가 실행되지 않았다는 것만 알립니다. 까닭을 짐작하거나 설정을 권하지 않습니다.
- `tendr inbound accept`는 Claude Code 안에서는 실행되지 않습니다. 사용자가 터미널에서 직접 켜야 합니다.
- `tendr inbound default`는 `accept` 전에 쓰던 값(예: `hold`)을 되돌려 놓습니다. 0.9.25는 그 값을 지웠으니, 0.9.25에서 둘 다 실행했다면 설정을 확인하세요.
- `CLAUDE_CONFIG_DIR`을 쓰면 Claude가 보여 주는 명령도 그 프로필의 설정을 바꿉니다.
- `tendr inbound keep`을 실행했으면 `tendr inbound`에 거절했다고 나와서, Claude가 다시 권하지 않습니다.
- 켜기 전 5분 안에 보류된 메시지는 켠 뒤에 전달될 수 있다는 것도 함께 알립니다.

업데이트: `claude plugin marketplace update clauder` 다음에 `claude plugin update tendr@clauder`를 실행합니다.

## [0.9.25] - 2026-12-29

**세션끼리 보낸 메시지가 보류되면 이제 까닭과 푸는 방법을 알려 줍니다.**

### 무엇이 문제였나

두 세션 중 하나만 권한 확인을 건너뛰면(bypass) Claude Code가 메시지를 보류합니다. 데스크톱 앱 세션은 승인 창을 띄울 수 없어서 메시지가 5분 뒤 사라졌습니다. tendr은 두 세션의 모드를 맞추라고 안내했지만, 휴대폰에서 연 세션은 모드가 다시 낮아져서 오래가지 않았습니다.

### 어떻게 고쳤나

- Claude가 보류된 까닭을 알리고, 앞으로 이런 메시지를 바로 받을지 한 번 묻습니다. 원하면 `tendr inbound accept`를 실행하세요. 사용자 설정의 `crossSessionInbound`를 켜고, 원래 파일은 백업해 둡니다.
- tendr이 알아서 켜지는 않습니다. 안전장치를 하나 푸는 일이라서, 켜면 권한을 묻는 세션이 묻지 않는 세션에 바로 일을 시킬 수 있습니다. `tendr inbound default`로 되돌리고, `tendr inbound keep`으로 다시 묻지 않게 합니다.
- macOS의 데스크톱 앱 세션끼리 확인했습니다. tmux, herdr, 리눅스에서도 같다고 Claude Code 문서에 나와 있습니다.

### 함께 고친 것

- `auto`, `acceptEdits`, `default` 세션끼리는 메시지가 통하므로, 이제 이때는 권한 모드 탓이라고 안내하지 않습니다.

### 업데이트하는 방법

`claude plugin marketplace update clauder` 다음에 `claude plugin update tendr@clauder`를 실행합니다.

## [0.9.24] - 2026-12-26

**앱에서 보관했던 세션을 `tendr restore`로 다시 켜면 이제 목록에 제대로 보입니다.**

### 무엇이 문제였나

앱에서 보관한 세션을 tmux나 herdr에서 다시 켜면 예전 휴대폰 주소를 그대로 썼습니다. 앱은 그 주소를 보관된 항목의 것으로 여겨서, 켜진 세션을 목록에 보여 주지 않고 링크를 열면 보관된 세션이라고 했습니다. 거기서 보관을 해제하면 같은 대화가 하나 더 켜졌습니다.

### 어떻게 고쳤나

- 이런 세션은 `tendr restore`가 휴대폰 주소를 새로 받아서 켭니다. 대화는 그대로 이어지고, 새 주소의 휴대폰 화면에는 이전 메시지가 보이지 않습니다.
- 앱에 보관된 항목이 무엇인지도 알려 줍니다. 그 항목은 보관된 채로 두세요. 앱에서 쓰고 싶으면 `restore` 대신 앱에서 보관을 해제하면 됩니다.

### 함께 고친 것

- `tendr restore --run <id>`가 48시간보다 오래된 대화도 찾습니다.
- `tendr reconnect`가 주소가 정말 바뀌었을 때만 새 주소라고 알려 줍니다.

### 업데이트하는 방법

`claude plugin marketplace update clauder` 다음에 `claude plugin update tendr@clauder`를 실행합니다.

## [0.9.23] - 2026-12-24

**휴대폰에서 보관하면 세션이 저절로 꺼지게 할 수 있습니다.**

- 새 설정 `tendr close --archived --auto 1`을 켜면, 휴대폰에서 보관한 tmux와 herdr 세션을 5분 동안 조용할 때 닫습니다. 기본은 꺼짐이고 `--auto 0`으로 다시 끕니다(macOS).
- 일하는 중이거나, 예약이나 보내지 않은 글이 있거나, 보관한 뒤 다시 쓴 세션은 닫지 않습니다. 대화는 언제나 남습니다.

## [0.9.22] - 2026-12-24

**휴대폰에서 보관한 세션이 목록에 되살아나지 않고, 명령 하나로 모두 닫을 수 있습니다.**

### 무엇이 문제였나

tmux나 herdr 세션은 휴대폰에서 보관해도 원격 연결만 끊기고 컴퓨터에서는 계속 돕니다. 그런 세션을 `tendr update`가 다시 켜면 Claude Code가 원격을 다시 연결해서, 휴대폰 목록에 또 나타났습니다.

### 어떻게 고쳤나

- `tendr update`, `tendr reconnect --all`, 자동 모드가 보관한 세션을 건드리지 않습니다. `update`는 어느 세션을 건너뛰었는지 알려 줍니다.
- `tendr list`와 `tendr status`에서 보관했지만 아직 돌고 있는 세션을 볼 수 있습니다.
- 새 명령 `tendr close --archived`는 그런 세션과 함께 사라질 것을 보여 주고, `--yes`를 붙이면 모두 닫습니다. 예약이나 백그라운드 작업이 있는 세션은 남겨 두니 이름을 대고 닫으면 됩니다.
- `tendr restart <세션>`은 보관한 세션도 다시 켭니다. 이때는 휴대폰 목록에 다시 나타납니다.

### 업데이트하는 방법

`claude plugin marketplace update clauder` 뒤 `claude plugin update tendr@clauder`를 실행합니다. 명령은 바로 쓸 수 있고, 열려 있는 세션은 `/reload-plugins`를 하거나 다시 켜면 새 글을 읽습니다.

## [0.9.21] - 2026-12-24

**대화가 길어져도 Claude가 세션 다루는 법을 끝까지 기억합니다.**

### 무엇이 문제였나

tendr에는 Claude에게 세션 다루는 법을 알려 주는 글(스킬)이 들어 있습니다. Claude Code는 긴 대화를 요약할 때 스킬의 앞부분만 남기는데, 이 글은 그보다 길었습니다. 그래서 대화가 길어지면 데스크톱 앱, 로그인, 다시 켜지 않아도 적용되는 것에 관한 뒷부분이 빠질 수 있었습니다.

### 어떻게 고쳤나

- 요약한 뒤에도 전부 남는 길이로 줄였습니다. 시키는 일에서 시작해 그 일에 맞는 명령을 바로 찾도록 순서도 바꿨습니다.
- 가끔 필요한 내용(데스크톱 앱에서 하는 자세한 순서, 로그인 문제)은 파일 두 개로 떼어, 그 일을 할 때만 읽습니다.

### 함께 고친 것

- 세션을 닫거나 끝내기 전에, 함께 끝나는 예약 작업과 백그라운드 작업을 먼저 보여 줍니다.
- 모든 세션을 새 버전으로 올릴 때는 `tendr update`를 씁니다. 한 세션을 먼저 다시 켜 보고, 돌아오지 않으면 거기서 멈춥니다.
- tmux나 herdr에서 "너 자신을 닫아 줘"라고 하면 되는 방법을 바로 말합니다. 그 세션에서 직접 `/exit`를 치거나 다른 세션에서 닫으면 됩니다.
- 데스크톱 앱에서 세션 이름을 바꾸면 휴대폰에 보이는 이름도 함께 바꿉니다.
- `TENDR_NAME_PREFIX=0`은 이름 앞에 붙는 말만 끕니다. 이름에 관한 다른 안내는 그대로 지킵니다.
- tmux에서만 로그인이 안 된 것으로 나올 때, 원래 값을 먼저 백업하고 토큰을 화면에 찍지 않는 방법으로 고칩니다.
- 오래 열어 둔 세션도 설치된 새 글을 찾아 읽고 따릅니다.
- `tendr status`와 `tendr close self`가 다음에 할 일을 바르게 알려 줍니다.

### 바뀐 것

- `tendr <명령> --help`가 모든 옵션과 기본값을 설명합니다.
- 새로 넣은 것: Claude가 스킬대로 하는지 흉내 낸 세션으로 확인하는 시험 20가지([`evals/`](evals/README.md)).

### 업데이트하는 방법

터미널에서 `claude plugin marketplace update`, `claude plugin update tendr@clauder`를 차례로 실행합니다. 열려 있는 세션에서는 `/reload-plugins`를 칩니다. 휴대폰으로 쓰는 데스크톱 앱 세션에서는 `/reload-skills`를 칩니다.

## 이전 판 (영어)

- [0.9](changelog/0.9.md)
- [0.8](changelog/0.8.md)
- [0.7](changelog/0.7.md)
- [0.6](changelog/0.6.md)
- [0.5](changelog/0.5.md)
- [0.4](changelog/0.4.md)
- [0.3](changelog/0.3.md)
- [0.2](changelog/0.2.md)
- [0.1](changelog/0.1.md)
