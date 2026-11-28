# PSA v22 플레이어 설치 안내

검색어: v22 V22 적용 설치 다운로드 가져오기 프리즘 프리즘런처 Prism mrpack import launcher Java Forge.
출처: 저장소 `docs/windows-client.md`의 「Windows 플레이어 설치」와 「파일 하나 가져오기」.
현재 문서의 파일은 `PSA-Forge-Full-Experimental-v22.mrpack`이며 운영자가 별도로 전달한다.
공개 GitHub 릴리스에 올라온 파일이라고 안내하지 말고, 배포 링크나 서버 주소를 지어내지 않는다.

Windows 플레이어는 Prism Launcher를 설치하고 Microsoft 계정으로 로그인한다.
Settings → Java에서 Java 자동 감지와 Mojang Java 자동 다운로드를 켠다. 이 팩은 Java 17이다.
전달받은 v22 `.mrpack`을 저장한 뒤 Prism의 **Add Instance → Import → 파일 선택 → OK**로
새 인스턴스로 가져온다. 모드 JAR을 하나씩 설치하지 않는다. 외부 모드 확인창이 나오면
전달 경로와 파일 SHA256을 확인한 뒤 본인이 신뢰 여부를 결정한다.
가져온 인스턴스가 Minecraft 1.20.1, Forge 47.4.20인지 확인한다.
16 GB 이상 PC에서는 Prism의 Edit → Settings → Java에서 최대 메모리 8192 MB를 첫 시작값으로 쓸 수 있다.
Launch → Multiplayer → Add Server에서 운영자가 별도로 준 서버 주소를 넣는다.

v22 파일 SHA256: `6e40efba54709938b155f033ff5b7ba82f116d6cc50784e8c2680e8ca8de2563`.
파일 자체의 새 Windows 가져오기와 게임 FPS를 이 문서만으로 새로 검증했다고 말하지 않는다.
