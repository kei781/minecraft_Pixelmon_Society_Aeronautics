# PSA 와인 숙성, 품질 별, 판매 가격

검색어: 와인 숙성 숙성통 고대 숙성통 효과 가격 판매가 품질 별 올리기 숙성할수록 wine aging cask ancient_cask aged_wine quality_food shipping bin.
출처: 운영팩 `kubejs/startup_scripts/customMachines/agingCask.js`, `ancientCask.js`,
`globalBlockEntityHandlers.js`, `globalRegistry.js`, `globalShippingBinHandlers.js`,
`powerfulMachines/qualityWasher.js`, `kubejs/client_scripts/blockEntityJei.js`,
`tooltips/addPriceTooltips.js`, `kubejs/server_scripts/loot/farmingLoot.js`.
Vinery 자체 동작 확인: 운영팩 `letsdo-vinery-forge-1.4.41.jar`
(SHA256 `5d7e11f6e2218562ce75d60788fdcfc9ccf59e4532757c18bf37759d5fc739ee`)의
`WineYears`, `DrinkBlockItem`를 2026-11-28에 별도로 확인했다. 역컴파일 파일은 이 자료에 포함하지 않는다.

Society의 숙성통(`society:aging_cask`)은 목록에 든 와인 등 원본을 받아 별도
`society:aged_*` 아이템을 만든다. 많은 와인은 게임 내 아침 진행 기준 10단계이고,
깨진 시계로 숙성통을 업그레이드하면 처리 시간이 절반이다. 고대 숙성통
(`society:ancient_cask`)은 숙성된 `society:aged_*`를 받아 `society:double_aged_*`로 만든다.
구체적인 단계는 품목마다 다를 수 있다. JEI에 `cask_aging`과 `ancient_aging` 레시피가
등록되어 있으므로 해당 와인이 가능한지 확인할 수 있다. 와인병을 그냥 오래 보관하는
행동을 Society 숙성통 처리와 같다고 설명하지 않는다.

이 팩의 Society 판매 기본값은 일반 와인 → 숙성 와인에서 4배,
숙성 와인 → 2회 숙성 와인에서 다시 4배로 계산된다. 예를 들어
`vinery:red_wine` 기본값 336, `society:aged_red_wine` 1344,
`society:double_aged_red_wine` 5376이다. 실제 표시/정산에는 다른 배수가 붙을 수 있다.
Vinery 병 자체의 숙성 연수는 월드 날짜와 병의 `Year`를 바탕으로 계산되며, 종류·설정에 따라
음용 효과의 강도와 지속 시간이 상한 안에서 좋아진다. 지속 시간 증가 설정이 없는 효과는
기본 지속 시간을 유지한다. 이 과정은 병의 `Year`,
`EffectAmplifier`, `EffectDuration`만 다루고, 품질 별이나 별도의 숙성품 아이템 ID를
만들지 않는다. 이 팩의 출하 가격 계산은 병의 아이템 ID와 `quality_food.quality`를 읽고
Vinery 숙성 연수/효과 태그를 읽지 않는다. **병의 효과가 좋아졌는데 품질 별과 출하 가격이
그대로인 것은 Vinery 병 숙성만 일어난 경우 정상**이다. 판매가를 올리는 Society 숙성통
처리는 별개다. 판매가가 그대로라면 먼저 병의 아이템 이름/ID가 `vinery:*`에서
`society:aged_*`로 바뀌었는지 본다.

품질 별은 숙성 단계와 별도인 `quality_food.quality` 값 1~3이다. 판매 계산은 이 값을
읽어 기본값에 각각 1.25배, 1.5배, 2배를 적용한다(일부 스킬·판매 배수는 별도).
숙성만 오래 한다고 별이 올라간다는 규칙은 이 스크립트에 없다. 품질을 올리는 질문이면
대상 아이템을 구분한다. **작물**은 고품질/최고품질 비료를 쓴 경작지와 씨앗 품질이
수확 품질 확률에 관여한다. `global.getCropQuality`는 작물 아래 경작지 비료와
씨앗 품질을 읽고 확률로 품질 0~3을 정하며, 수확 결과에 품질 정보를 붙인다.
이미 완성된 와인병의 별을 나중에 올리는 방법은 이 근거에서 확인되지 않는다.
`society:quality_washer`는 품질 정보를 **제거**하므로 품질 향상용으로 추천하지 않는다.
