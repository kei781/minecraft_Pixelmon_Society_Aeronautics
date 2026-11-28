# Pixelmon 필드 렌더 후보 (NOH-184)

## 적용 범위

v22 클라이언트에는 `PSA-Pixelmon-Field-Visuals-0.3.0.jar` 하나를 추가한다. 기존
`PSA-Pixelmon-Render-Compat-0.2.0.jar`와 `graphics.yml`은 바꾸지 않는다.
Forge의 `모드 > PSA Pixelmon field visuals > Config` 화면에서 필드 애니메이션과
필드 그림자를 각각 켜고 끈다. 개인 클라이언트 설정에 두 값이 저장되고 바로
적용된다. 기본값은 모두 꺼짐이다. 아래 필드 억제 설명은 해당 항목이 꺼졌을 때다.
Pixelmon 9.2.3의 `PokemonShimLayer.renderPixelmon`에서 `PixelmonEntity`가
로컬 전투·관전 중이 아니고 `battleController`가 없으면 애니메이션 종류에
관계없이 기존 비애니메이션 분기로 보낸다. 이 분기는 bind pose 정점을 복원하고
`PixelmonModelSmd.setupForRender` → `updateAnimation` →
`ValveStudioModel.animate`를 건너뛴다. 필드의 `IDLE`, `WALK`, `FLY`, `SWIM`
및 기타 애니메이션이 정지한다. 로컬 전투·관전이나 확인 가능한 개별 포켓몬
전투에서는 원래 애니메이션을 복구한다. 이동 AI와 서버 엔티티 위치는 변경하지
않는다. PC 등 GUI 모델은 월드 렌더 패스 밖이므로 원래 애니메이션을 유지한다.
비행·수영 포켓몬은 움직이면서 정적인 bind pose로 보일 수 있다.
다른 플레이어의 근처 전투는 클라이언트에 동기화된 전투 여부를 항상 확인할 수 없어,
그 포켓몬의 필드 포즈도 정지할 수 있다. 전투 로직은 바꾸지 않는다.

필드 그림자 항목이 꺼진 경우 `AbstractPokemonRenderer`가 쓰는 Pokémon ground shadow radius
두 곳을 0으로 고정한다. Pokémon의 투명도 필드는 건드리지 않는다. Oculus 1.8.0이
`ShadowRenderer.ACTIVE`로 표시하는 shader shadow-map pass에서는
필드 `PixelmonEntity` 렌더만 건너뛴다. 로컬 전투·관전이나 확인 가능한 개별
포켓몬 전투에서는 두 그림자를 모두 복구한다. 메인 패스와 다른 엔티티의
그림자는 유지한다.
이 shader 경로는 기존 Oculus가 설치된 v22에만 맞으며 실제 셰이더 화면 확인이
필요하다.

서버에는 별도 `PSA-Pixelmon-Ambient-Cry-0.1.0.jar`를 추가한다. Minecraft
`Mob.m_8032_`의 ambient 호출에서 Pokémon만 열 번 중 한 번 통과시킨다.
기존 시험 기회/80틱 재설정은 유지된다. 직접 호출하는 전투 사운드 경로는
이 훅에 해당하지 않는다. 통계적 장기 빈도는 약 1/10이며 정확한 시간 간격은
난수에 따라 다르다. 전용 서버에만 설치하고 클라이언트의 사운드 파일은 바꾸지 않는다.

## 검증

- 정확한 v22 `.mrpack` SHA256 `6e40efba54709938b155f033ff5b7ba82f116d6cc50784e8c2680e8ca8de2563`에서
  모드 356개의 SHA256 목록을 만들었다. Pixelmon 9.2.3과 기존 렌더 호환 JAR의
  해시는 각각 `8f2777f5...`와 `61ecf134...`로 맞는다.
- Java 17로 정확한 Pixelmon 9.2.3, Oculus 1.8.0, Minecraft 1.20.1 SRG 및
  Forge 47.4.20 라이브러리에 대해 두 JAR을 컴파일했다. 원본 모드 클래스는
  결과물에 포함하지 않는다.
- v22에서 추출한 실제 모드 356개를 임시 인스턴스로 만들어 클라이언트 설치와
  복원을 실행했다. 원본 모드의 전체 해시를 양쪽에서 확인했다. 모드 하나를
  변경한 부정 검사는 설치를 거부했다.
- 별도 로컬 Pixelmon+Forge 전용 서버가 서버 JAR와 함께 `Done`에 도달했고
  정상 종료했다. Mixin이 내보낸 실제 `Mob.class`에서 ambient 호출 직전에
  Pokémon 판별 및 `nextInt(10)` 취소 분기를 확인했다. 원본 Pixelmon의
  데이터 오류 로그는 이 검사의 성공으로 간주하지 않았다.
- 정확한 현행 315개 모드 checksum·프로필·시작 스크립트 사본으로 서버
  배포 도구의 사전 검사, 316개 설치, 315개 원본 복원을 완료했다.
- 0.2.0 선행 후보는 격리 Prism 356개 모드와 별도 316개 모드 서버에서 실제
  접속과 월드 진입을 완료했다. LevelRenderer·Pixelmon 렌더 믹스인이 적용됐다.
  시험용 프로브의 60초 월드 샘플에서 필드 WALK 405회, IDLE 3346회, 기타
  39회가 비애니메이션 분기로 들어갔고 setup 0회, reset 3784회, 바닥 그림자
  반경 0이 3790회였다. 이는 0.2.0의 필드 경로 증거이며 0.3.0 옵션 UI의
  실행 검사는 아직 아니다.
- 서버 배포 도구의 백업 복사 실패·설치 중 쓰기 실패·중간 복원 실패를
  자동 회귀 검사로 재현해 원본 보존 또는 복원 재시도를 확인했다.
- Pixelmon 9.2.3의 포켓몬 엔티티 상속 단계에는 `Mob.m_8032_` 재정의가
  없다. Oculus 1.8.0 JAR의 `mods.toml` 버전 문자열도 `1.8.0`이다.

Forge 1.20.1의 `displayTest` 규칙에 맞춰 서버 JAR은
`IGNORE_SERVER_VERSION`, 클라이언트 JAR은 `IGNORE_ALL_VERSION`을 선언한다.
그러므로 추가 JAR이 없는 기존 v22 클라이언트와 서버의 모드 목록 호환을
의도한다. 0.2.0 선행 후보와 별도 서버의 접속·월드 로드는 관찰했다.

0.3.0 옵션 조작·전투 복귀·셰이더 화면과 FPS의 실행 검사는
**아직 하지 않았다**. 필드 bone 계산은 줄지만
`SmdModel.buildVBO` 정점 제출은 매 프레임 남는다. 성능 향상 수치를 주장하지
않는다. 실제 v22 Windows 인스턴스의 반복 A/B에서 화면·프레임 시간을 확인해야
기본 배포로 승격할 수 있다.

## 설치·복원

일반 플레이어에게는 `PSA-v22-Pixelmon-Field-Visuals-Candidate-0.3.0.zip`을
제공한다. 안의 JAR 하나를 종료된 v22 Prism 인스턴스 `minecraft/mods`에
복사하고 되돌릴 때 같은 JAR만 제거한다. ZIP의 README에 적힌 v22 대상과
미검증 범위를 확인한다. Python은 일반 플레이어에게 필요하지 않다.

게임을 종료한 뒤, v22를 가져온 Prism 인스턴스의 `minecraft` 폴더를 지정한다.
설치 도구는 원본 356개 JAR 전부를 v22 목록과 비교하고, 새 JAR만 추가한다.
기존 렌더 호환 JAR, 설정, 개인 월드/계정은 변경하지 않는다. 인스턴스 안에
설치 영수증을 저장하며 복원 때 해시를 다시 확인한다.

```sh
python3 tools/install_pixelmon_field_visuals.py \
  --game-dir /path/to/Prism/instances/PSA-v22/minecraft \
  --install dist/PSA-Pixelmon-Field-Visuals-0.3.0.jar
python3 tools/install_pixelmon_field_visuals.py \
  --game-dir /path/to/Prism/instances/PSA-v22/minecraft --rollback
```

운영 서버는 중지 상태에서만 `tools/stage_pixelmon_ambient_cry.py`로 추가한다.
이 도구는 현재 315개 모드 및 item-lock 포함 원본의 스크립트·프로필·목록
정확한 해시를 요구한다. `deployment/server-control-ambient-cry.patch`는 기존
item-lock 검사를 보존하고 ambient JAR 해시·프로필 선언·316개 개수를 더한다.
원본 세 파일은 서버 안의 별도 백업 폴더에 보관하고 rollback은 바이트 단위로
복원한다. 서버 중지·시작은 운영 변경과 함께 조율한다.

```sh
python3 tools/stage_pixelmon_ambient_cry.py \
  --server-root /path/to/owned/server \
  --preflight dist/PSA-Pixelmon-Ambient-Cry-0.1.0.jar
# 서버를 정상 중지한 뒤
python3 tools/stage_pixelmon_ambient_cry.py \
  --server-root /path/to/owned/server \
  --apply dist/PSA-Pixelmon-Ambient-Cry-0.1.0.jar
# 이상이 있으면 정상 중지한 뒤
python3 tools/stage_pixelmon_ambient_cry.py \
  --server-root /path/to/owned/server --rollback
```
