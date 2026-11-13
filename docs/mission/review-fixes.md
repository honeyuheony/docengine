# mission-1 review-fixes 노드: 회사 리뷰의 나머지 결함

2026-11-12 회사 코드 리뷰가 낸 결함 22건 가운데 서버(D1·D2·D4·D18·D20~D22), 호환 계층(D9·D10·D11·D19), hwp 제목(D7)을 뺀 나머지를 다룬다. 브랜치는 `mission/review-fixes`이고 `feat/001-m0-m1-foundation`(6c62584)에서 갈라졌다.

## 결함별 판단

| 결함 | 판단 | 수정 없이는 실패하는 시험 |
|---|---|---|
| D3 hwpx가 등록되지 않았는데 소개 문서는 읽는다고 적음 | 등록하지 않음, 소개 문서를 고침(아래) | `tests/acceptance/test_req_eng_013_hwpx_engine.py::test_d3_hwpx_is_not_registered_so_parse_is_missing_component` |
| D5 공개·내부 재처리 판정이 반대 | 고침 | `tests/acceptance/test_review_fixes_versions_and_chunks.py::test_d5_newer_*` 두 건 |
| D6 청크가 상한+1자 | 고침 | 같은 파일 `test_d6_space_at_the_ceiling_keeps_every_chunk_within_the_ceiling[120]` |
| D8 쪽을 모르는 글이 섞인 청크의 쪽 범위 | 고치지 않음(아래) | 해당 없음. 지금 규칙(상자가 있는 요소의 쪽만 씀)을 지키는 `test_d8_*` 네 건(실제 hwp 두 문서 포함)을 둔다 |
| D12 운영체제 메모리 상한 | 미룸(아래) | 없음 |
| D13 시험이 개발 기계 경로를 기본값으로 씀 | 고침 | 시험 자체의 결함이라 별도 시험 대신 말뭉치 없는 전체 실행으로 확인(아래) |
| D14 playwright 시험의 순서 의존 | 고침 | `tests/bench/test_browser_launch_failure.py` |
| D15 의존 라이선스 목록이 없음 | 고침(문서) | `tests/acceptance/test_review_fixes_third_party.py`: 설치 묶음의 전이 의존 전체가 `THIRD_PARTY.md` 의존 표에 있는지 집합으로 비교 |
| D16 hwpx 부품을 상한 없이 통째로 풂 | 고침(등록하지 않은 hwpx 읽기 코드에서) | `test_req_eng_013_hwpx_engine.py`의 `test_d16_section_expanding_past_the_limit_is_limit_exceeded`(풀린 크기), `test_d16_paragraph_bomb_is_limit_exceeded_within_th61_memory`(기록 수), `test_d16_attribute_and_text_bombs_are_limit_exceeded_within_th61_memory` 네 건(속성·긴 글), `test_d16_input_filling_both_limits_is_read_within_th61_memory`(두 상한을 함께 채운 정상 입력) |
| D17 문서마다 프로세스를 띄우고 늘 조판함 | 미룸(아래) | 없음 |

「수정 없이는 실패」는 고치기 전 `src`를 `git archive`로 scratch에 풀고 `PYTHONPATH`로 앞세워 같은 시험을 돌려 확인했다. 실패 출력은 다음과 같다.

| 결함 | 고치기 전 출력 |
|---|---|
| D3 | 등록을 되살린 상태(같은 프로세스에서 `HwpxEngine`을 등록부에 넣음): `assert FormatCode.HWPX in REGISTRY.missing_formats()`가 `AssertionError` |
| D5 | `assert True is False`(document_model+1 정본, schema 99.0 정본) |
| D6 | `assert 121 <= 120` |
| D14 | `Failed: DID NOT RAISE RuntimeError` |
| D15 | `Left contains 32 more items, first extra item: 'anyio'`(고치기 전 `THIRD_PARTY.md`) |
| D16 | 풀린 크기: 등록 전 `MISSING_COMPONENT is LIMIT_EXCEEDED` 단언 실패, 등록하고 부품 읽기만 되돌린 사본 `DID NOT RAISE ParseError`. 기록 수: 1a26a69 코드에서 `'OK' == 'LIMIT_EXCEEDED'`. 속성·긴 글 네 건: d3d49ee 코드에서 모두 `'OK' == 'LIMIT_EXCEEDED'`. 두 상한을 함께 채운 입력: d3d49ee 코드에서 `'ENGINE_CRASH' == 'OK'`(옛 풀린 크기 상한 1GiB까지 커진 입력에서 엔진이 3,378MiB를 쓰다가 시험이 건 주소 공간 상한에서 `MemoryError`) |

### D3 hwpx(등록하지 않음)

- 판단: hwpx 엔진을 등록하지 않고, README가 hwpx를 읽지 않는다고 적는다. `api.parse`·명령줄·변환 서버·호환 계층은 6c62584와 같이 hwpx에서 `MISSING_COMPONENT`로 끝난다. 지휘자 결정이다.
- 이유 1: 이 노드가 `HwpxEngine`(`src/docengine/engines/hwpx/engine.py`)을 등록해 hwpx 입력으로 메모리를 쓰게 하는 길을 처음 열었고, 세 번의 검토가 모두 같은 영역(작은 hwpx 파일로 TH-61, 즉 문서 하나를 처리하는 프로세스의 최대 RSS 2GiB를 넘김)에서 불합격을 냈다. 안전하게 읽을 수 없으면 읽지 않는 편이 낫다.
- 이유 2: hwpx는 이번 목표 형식(hwp 5.0, docx, xlsx, pdf, 이미지, pptx)에 없다. 끝선 c1은 「읽거나, 읽지 못한다면 소개 문서가 그렇게 적는다」로 둘 다 허용한다.
- 남긴 것: `HwpxEngine`과 읽기 코드(`src/docengine/engines/hwpx`), 이번에 넣은 상한(풀린 XML 바이트 48MiB, 기록 수 490만, DTD 거절, 부품을 풀면서 파서에 넘기기, 아래 D16)은 지우지 않았다. 등록부에 없으므로 `api.parse`·서버·명령줄·호환 계층·점수판에서 닿지 않는다. 시험은 시험 안에서만 쓰는 등록부(`EngineRegistry`)에 `HwpxEngine`을 넣어 이 코드를 그대로 부른다.
- 세 번의 검토가 찾은 길(모두 등록했던 동안, 6c62584에서는 hwpx가 `MISSING_COMPONENT`라 없던 길):

  | 검토 | 입력 | 결과 |
  |---|---|---|
  | 첫째 | 최소 문단 150만 개 | 기록 수 상한이 없어 메모리 2.66GB |
  | 둘째 | 속성 2,000개 요소 3만 개, 속성 1천만 개, 글 1,000MiB 하나, 1,000자 문단 69만 개 | 기록 수 상한을 피해 엔진 2,101~3,053MiB |
  | 셋째 | 구역 항목 이름 `Contents/section` + 4,300자리 수 + `.xml`, 빈 문단 30만 개(12,200바이트, 풀린 XML 2.1MB, 기록 150만) | 두 상한 아래에서 OK, 호출자 2,909MiB·엔진 2,699MiB. 그 수가 구역 안 모든 요소 id에 복사된다 |
  | 셋째 | 칸의 `rowAddr`를 4,300자리로 둔 표, 칸 안 빈 문단 20만 개(2,684바이트) | OK, 호출자 1,963MiB |
  | 셋째 | `<hp:tbl rowCnt="1" colCnt="90000000">`에 칸 하나(614바이트) | `api.parse`는 호출자 50MiB로 OK, `api.to_markdown`이 markdown 810MB를 만들며 호출자 2,969MiB |

- 등록을 다시 하려면 먼저 막아야 할 것:
  - 요소 id 길이: 구역 번호(ZIP 항목 이름에서 읽음, `document.py`의 구역 읽기), 칸 주소(`rowAddr`·`colAddr`), 병합 크기(`rowSpan`·`colSpan`), 표 크기(`rowCnt`·`colCnt`)에 실제 문서 최댓값의 몇 배 같은 상한을 두거나, 요소 id 길이를 기록 수나 바이트에 더해 센다. 4,300자리를 넘는 수와 숫자가 아닌 주소는 지금 `int()`의 `ValueError`로 `ENGINE_CRASH`가 되므로 `CORRUPT`로 바꾼다.
  - 표 크기: `rowCnt`·`colCnt`를 칸 위치에서 다시 계산하거나 상한을 둔다. markdown(`_plain_grid`·`_flattened_grid`)과 호환 계층(`docparse.read_table_grid`)이 `TableInfo`의 행·열 수만큼 격자를 만들기 때문이다(아래 「다른 형식의 표 크기 증폭」).
  - ZIP 항목 수: 형식 판별에서 끝 레코드(EOCD)의 항목 수를 먼저 읽어 상한과 비교한다(아래 남은 한계).
  - 깊은 중첩: 깊이 2,000 중첩 표가 `RecursionError`로 `ENGINE_CRASH`가 되므로 중첩 깊이 상한을 두고 `LIMIT_EXCEEDED`로 끝낸다.
  - 시험 공백: 부품을 풀면서 파서에 넘기는 수정(4e9bb36)을 지키는 시험이 없다(셋째 검토의 결함 3). 통째로 읽기로 되돌려도 지금 D16 시험이 모두 통과한다.
- 확인(측정함, 0ef3252, 주소 공간 상한 3.5GB): 셋째 검토의 재현 입력 세 개를 각 입구에 넣었다. `api.parse`는 `MISSING_COMPONENT`, 호환 계층 `docparse.build_document`는 `FormatNotInstalledError`, 점수판 러너(`bench/docengine_runner.py`의 `_convert`)는 `MISSING_COMPONENT`, 변환 서버 `/v1/convert`는 501 `MISSING_COMPONENT`, 명령줄 `docengine md`는 종료 코드 3으로 끝났다. 엔진 프로세스를 띄우지 않았고(하위 프로세스 최대 RSS 0) 호출자 최대 RSS는 50~176MiB였다. 서버 `/v1/health`의 `formats`에 hwpx가 없다. 형식 판별(`api.detect`)은 지금도 hwpx를 hwpx로 알아본다.

### D16 hwpx 읽기 코드의 상한

등록하지 않은 읽기 코드에 남긴 상한이다. 아래 측정은 등록했던 동안(b1e5837~7860f5d)에 `api.parse`로 한 것이다.

- 부품은 OOXML과 같은 `parse_part`(`src/docengine/engines/ooxml.py`)로 읽는다. ZIP 항목을 64KiB 조각으로 풀 때마다 풀린 바이트를 감시기에 더하고 곧바로 expat에 넘기며, `TreeBuilder`가 요소 트리를 모은다. 부품을 다 풀거나 트리를 다 만든 뒤에 세면 메모리를 이미 쓴 뒤이기 때문이다. DTD가 있는 부품은 expat의 문서 형식 선언 처리기에서 CORRUPT로 거절한다(엔티티 확장 폭탄과 외부 엔티티 읽기를 함께 막음).
- 상한은 둘이고 먼저 닿는 쪽이 끊는다(`src/docengine/engines/limits.py`의 `_HWPX`).
  - 풀린 XML 바이트 48MiB(50,331,648바이트): 구역·머리말 XML처럼 문서 모델을 만들려고 푸는 부품 바이트의 합이다. 그림 같은 이진 부품은 풀지 않으므로 세지 않는다. 속성·글·태그가 모두 이 바이트에서 나오므로 모양을 바꾼 폭탄이 같은 상한에 걸린다.
  - 기록 수 490만: 시작 태그 하나가 기록 1이고, 문서 모델 요소마다 docx·pptx·ODF와 같은 무게 4를 더한다. 바이트는 작은데 요소가 아주 많은 입력(빈 문단 7바이트마다 문서 모델 요소 하나)을 막는다.
  - 상한 값의 근거(측정함, 상한을 끈 합성 hwpx, 최소 문단 하나가 기록 7): 10만 문단 호출자 262MiB·엔진 162MiB, 30만 672MiB·389MiB, 50만 993MiB·654MiB, 69만 1,595MiB·790MiB, 70만(기록 490만) 1,618MiB·794MiB. 70만 문단에서도 TH-61(문서 하나 RSS 2GiB) 안이다.
- 바이트 상한 값의 근거(측정함, 2026-11-12~13, 이 기계, `/usr/bin/time -v`와 하위 프로세스 `getrusage`로 호출자·엔진 최대 RSS를 따로 잼).
  - 메모리는 풀린 바이트에만 비례하지 않는다. 같은 16MiB에서 빈 문단(`<hp:p/>`)은 호출자 3,226MiB, 긴 글 하나는 101MiB였다. 문서 모델 요소 하나가 호출자에서 약 1.4KB를 쓰기 때문이다. 그래서 바이트 상한은 「바이트가 메모리를 정하는 모양」의 기울기와 「기록 상한 바로 아래에서 통과하는 입력」의 메모리를 더해 정했다. 한 입력이 두 예산을 함께 쓸 수 있어서다.
  - 기울기(상한을 끄고 같은 모양을 32MiB와 64MiB로 읽은 최대 RSS 차이를 32로 나눔, MiB당 MiB):

    | 모양 | 엔진 32MiB → 64MiB | 엔진 기울기 | 호출자 32MiB → 64MiB | 호출자 기울기 |
    |---|---|---|---|---|
    | 요소 하나에 속성 몰기(`a0="1" a1="1" …`) | 650 → 1,177 | 16.5 | 63 → 74 | 0.3 |
    | 네임스페이스 선언 몰기 | 459 → 849 | 12.2 | 63 → 76 | 0.4 |
    | 이모지 섞인 1,000자 문단 | 371 → 672 | 9.4 | 271 → 491 | 6.9 |
    | 이모지 하나 섞인 긴 글 하나 | 309 → 565 | 8.0 | 211 → 370 | 5.0 |
    | 긴 속성 값 하나 | 258 → 451 | 6.0 | 50 → 51 | 0.0 |
    | ASCII 1,000자 문단 | 185 → 318 | 4.2 | 169 → 290 | 3.8 |
    | 긴 글 하나(ASCII) | 149 → 245 | 3.0 | 115 → 178 | 2.0 |
    | 요소마다 속성 2,000개 | 150 → 250 | 3.1 | 52 → 53 | 0.0 |
    | CDATA | 173 → 247 | 2.3 | 101 → 152 | 1.6 |
    | 문자 참조(`&#x1F600;`) | 110 → 197 | 2.7 | 79 → 108 | 0.9 |

    이모지 하나가 섞이면 파이썬 문자열 전체가 글자당 4바이트가 되어 ASCII보다 기울기가 커진다.
  - 기록 상한 바로 아래에서 통과하는 입력(기본 상한, 결과 OK): 빈 문단 97.9만 개(6.5MiB) 호출자 1,353MiB·엔진 852MiB, 최소 문단 69.9만 개(29.3MiB) 1,241MiB·741MiB, 빈 칸 79만 개짜리 표(41.0MiB) 1,555MiB·871MiB, 깊이 40 중첩 표(39.3MiB) 1,646MiB·1,106MiB.
  - 두 상한을 함께 채운 입력(기본 상한, 결과 OK): 깊이 40 중첩 표를 기록 480만까지 넣고 이모지 섞인 문단으로 48MiB까지 채운 것이 호출자 1,692MiB·엔진 1,182MiB로 가장 무거웠다. 빈 문단 92만 개 + 이모지 섞인 문단은 1,561MiB·1,160MiB, 빈 문단 97.9만 개 + 속성 몰기는 1,360MiB·945MiB였다. 이 셋은 바이트·기록으로 메모리가 정해지는 모양 가운데 가장 무거운 것일 뿐이다. 셋째 검토가 찾은 긴 구역 번호·칸 주소와 큰 `colCnt` 입력은 두 상한 아래에서 2,909MiB·2,969MiB를 썼으므로, 두 상한이 hwpx 입력의 메모리를 TH-61 안으로 묶는다고 말할 수 없다.
- 정상 문서가 걸리지 않는지(측정함): hwpjs 시험 자료 46건과 rhwp 표본(`samples`) 579건, 모두 625건을 기본 상한으로 읽었다. 617건을 읽었고 8건은 암호 문서이거나 zip이 아니어서 CORRUPT였다(d3d49ee에서도 같음). 상한에 걸린 문서는 0건이다. 풀린 XML 바이트는 중앙값 106,070, 90번째 백분위 1,108,590, 99번째 백분위 5,063,442, 최댓값 11,495,279(`2025 행정업무운영 편람(최종).hwpx`)라 상한은 최댓값의 약 4.4배다. 기록 수 최댓값은 247,196(`hwp3-sample10-hwpx.hwpx`)이다.
- 부품 읽기를 바꾼 뒤에도 실제 hwpx 625건의 요소 트리 해시(id·종류·글·제목 등급·표·칸 정보), 풀린 바이트, 기록 수, 오류 코드가 d3d49ee 코드와 모두 같았다.
- 모양별 폭탄(측정함, 기본 상한, 모두 LIMIT_EXCEEDED):

  | 모양 | 파일 | 풀린 XML 바이트 | 끊은 상한 | 엔진 최대 RSS | 호출자 최대 RSS |
  |---|---|---|---|---|---|
  | 최소 문단만 많음 | 391,313 | 134,217,788 | 바이트 | 515MiB | 51MiB |
  | 요소마다 속성 2,000개 | 2,551,030 | 134,206,682 | 바이트 | 202MiB | 55MiB |
  | 요소 하나에 속성 몰기 | 24,471,614 | 134,217,807 | 바이트 | 139MiB | 97MiB |
  | 긴 글 하나(ASCII) | 131,177 | 134,217,832 | 바이트 | 100MiB | 51MiB |
  | 이모지 하나 섞인 긴 글 하나 | 131,185 | 134,217,836 | 바이트 | 99MiB | 50MiB |
  | ASCII 1,000자 문단 많음 | 339,549 | 134,217,600 | 바이트 | 120MiB | 51MiB |
  | 이모지 섞인 1,000자 문단 많음 | 338,270 | 134,217,212 | 바이트 | 258MiB | 51MiB |
  | 깊이 40 중첩 표 | 518,401 | 134,211,916 | 바이트 | 555MiB | 51MiB |
  | 빈 칸 많은 표 | 391,362 | 134,217,737 | 바이트 | 597MiB | 51MiB |
  | 빈 문단(`<hp:p/>`) 많음 | 196,210 | 134,217,789 | 기록 수 | 465MiB | 51MiB |
  | 빈 요소(`<a/>`) 많음 | 131,176 | 134,217,788 | 기록 수 | 464MiB | 50MiB |
  | 부품 5,000개로 나눔 | 1,613,261 | 134,835,061 | 바이트 | 519MiB | 56MiB |
  | 부품 78.8만 개로 나눔 | 178,735,081 | 134,217,619 | 바이트 | 927MiB | 711MiB |
  | 검토 폭탄: 속성 2,000개 요소 30,000개 | 10,756,469 | 566,910,188 | 바이트 | 210MiB | 71MiB |
  | 검토 폭탄: 속성 1천만 개 | 23,586,709 | 128,889,085 | 바이트 | 138MiB | 95MiB |
  | 검토 폭탄: 글 1,000MiB 하나 | 1,019,915 | 1,048,576,231 | 바이트 | 100MiB | 52MiB |
  | 검토 폭탄: 1,000자 문단 69만 개 | 1,815,652 | 719,670,188 | 바이트 | 121MiB | 54MiB |

  검토 폭탄 네 개는 d3d49ee에서 LIMIT_EXCEEDED 없이 엔진 2,101~3,053MiB를 썼다(둘째 검토의 측정). 엔진 값은 spawn이 fork한 뒤 exec하면서 부모의 RSS를 물려받아 호출자 값보다 작게 나오지 않는다. 부품 78.8만 개는 메모리가 풀린 바이트보다 ZIP 항목 수를 따라간다(아래 우회 시도).
- 상한을 피하려는 시도(측정함, 기본 상한):

  | 시도 | 결과 | 엔진·호출자 최대 RSS |
  |---|---|---|
  | 엔티티 확장 폭탄(DTD 내부 엔티티 9단) | CORRUPT(DTD 거절) | 51·51MiB |
  | 같은 폭탄을 UTF-16으로 저장 | CORRUPT(DTD 거절) | 51·50MiB |
  | 외부 엔티티(`SYSTEM "file:///etc/passwd"`) | CORRUPT(DTD 거절) | 51·50MiB |
  | 주석 128MiB | LIMIT_EXCEEDED(바이트) | 51·51MiB |
  | CDATA 128MiB | LIMIT_EXCEEDED(바이트) | 90·51MiB |
  | 문자 참조 128MiB | LIMIT_EXCEEDED(바이트) | 73·51MiB |
  | 네임스페이스 선언 128MiB | LIMIT_EXCEEDED(바이트) | 140·100MiB |
  | 긴 속성 값 하나 128MiB | LIMIT_EXCEEDED(바이트) | 116·51MiB |
  | UTF-16 긴 글 256MiB | LIMIT_EXCEEDED(바이트) | 76·51MiB |
  | 같은 이름의 구역 항목 2,000개(목록이 같은 부품을 2,000번 가리킴) | LIMIT_EXCEEDED(바이트, 항목마다 다시 셈) | 663·345MiB |
  | 빈 ZIP 항목 300만 개(286MB 파일, 풀린 XML 232바이트) | OK, 상한에 걸리지 않음 | 2,046·2,046MiB |

  주석은 파서가 버리고, 엔티티는 DTD를 받지 않으므로 상수 엔티티 5개와 문자 참조만 남는다. 둘 다 원문 바이트보다 커지지 않는다. 긴 글은 `TreeBuilder`가 끝 태그까지 한 요소의 글을 모으지만, 넘긴 바이트가 상한을 넘는 순간 끊기므로 한 글이 48MiB를 넘지 못한다. 마지막 시도는 아래 남은 한계에 적었다.
- 등록했던 동안의 읽기 확인: hwpjs 시험 자료의 hwpx 45건 중 44건을 읽었고 1건은 암호 문서라 `ENCRYPTED`였다. 44쌍 모두 hwpx와 hwp5의 요소(id·종류·글)가 같았다. hwp5와 비교하면 hwpx 결과에는 쪽 보기(조판 엔진이 없어 `RENDER_DEGRADED` 경고), 앞머리의 `format_version`·`page_count`, 목록 표지, 그림 파일 경로, 수식 LaTeX, 칸 테두리가 없었다. 다시 등록할 때 README에 적어야 할 한계다.

### D5 재처리 판정

`api.needs_reprocess`는 `versions.needs_reprocess`의 스키마·문서 모델·쪽 모델 판정 가운데 하나라도 `none`이 아니면 참이다. 더 새 판의 정본은 거짓이다. 뷰 출력 판은 정본에 없으므로 보지 않는다. `docs/api/README.md`의 설명도 고쳤다.

### D6 청크 상한

공백이 상한 위치(상한+1번째 글자)에 있으면 그 공백 앞에서 자른다. 다음 청크가 공백으로 시작하지만 글자는 잃지 않는다.

### D8 청크 쪽 범위(고치지 않음)

- 판단: 고치지 않는다. 청크의 쪽 범위는 6c62584와 같이 청크에 든 요소 가운데 자기 상자가 있는 요소의 쪽으로만 낸다. 지휘자 결정이다.
- 근거: 이 노드에서 두 규칙을 시도했고, 둘 다 실제 문서에서 고치기 전보다 나빴다.
  - 쪽을 모르는 글이 섞이면 null(리뷰가 적은 docparse 규칙, e63d4b9): H1 표본 221건에서 쪽이 있는 청크가 5,334에서 4,605로 줄었다(측정함). hwp는 크게 쪼개진 표에서 칸 문단에 자기 상자를 두지 않는 경우가 있어, `issue2063_huge_cellbreak_table.hwp`는 661개 청크가 모두 쪽을 잃었다.
  - 상자 없는 글에 가장 가까운 조상(구역 제외)의 쪽을 물려줌(d01e0f1·f91f9a6): H1 548건 상한 1,200자에서 범위가 바뀐 청크 35개, 쪽을 잃은 청크 9개였다(측정함). docx 36건은 쪽 있는 청크가 4,327에서 4,221로 줄었다. 검토 담당이 정답 PDF(hwp5는 말뭉치의 한글 변환 PDF)로 대조한 결과 넓어진 35개 가운데 29개는 고치기 전 범위가 실제 쪽을 이미 다 덮었는데 범위만 넓어졌고(예: `issue1949_giant_cell_nested_tables_perf.hwp` (75, 76) → (1, 115), `task2287__1342000_edu_curriculum_map.hwp`의 두 쪽 범위 12개가 모두 (120, 145)), 좋아진 것은 6개였다. 쪽을 잃은 9개 가운데 5개는 고치기 전 범위가 맞았다(1쪽 문서의 글상자 문단이 null이 됨).
  - 리뷰의 재현(두 쪽 PDF에서 1쪽 문단의 상자를 지우면 (2, 2))은 합성 입력에서만 나오고, 실제 문서에서는 고치기 전 값이 대부분 맞았다.
- 되돌림 확인: 6c62584의 `chunks.py`와 지금 `chunks.py`로 같은 정본의 청크를 만들어 `page_start`·`page_end`를 비교했다(아래 「고친 범위 밖에서 달라진 것」).
- 시험: `test_d8_*` 네 건이 지금 규칙을 지킨다. 상자 없는 글은 범위에 들지 않고, 구역의 쪽을 물려받지 않으며, 실제 hwp 두 문서(task2287, issue1949)의 모든 청크 범위가 상자 있는 요소의 쪽 최소·최대와 같다. 이 네 건은 1a26a69 코드에서 `(1, 115) == (75, 76)` 등으로 실패한다. 처음 시험 여섯 건 가운데 공백 글 시험은 공백 글을 따로 다루는 규칙이 없어져서, 합성 칸 시험은 고치기 전에도 칸 요소 자신의 상자가 범위에 들어가 전제가 틀려서 뺐다. 조상 물려받기 회귀는 실제 hwp 시험이 잡는다.
- 다시 열 조건: hwp 엔진이 큰 표의 칸 문단에도 상자를 두게 되거나, 쪽을 모르는 요소의 위치를 정답 PDF로 검증할 수 있게 되었을 때.

### D13 시험 건너뛰기

- 건너뛰는 조건은 `tests/external_inputs.py` 한 곳에 있다. conftest가 시험의 `corpus`·`viewer_npm`·`browser` 표시를 보고 그 함수로 건너뛴다. 도우미를 conftest에 직접 두지 않은 것은 `tests/unit/model/conftest.py`와 모듈 이름이 같아 시험 파일에서 import할 수 없기 때문이다(추론함: pytest가 rootdir 없는 conftest를 `conftest` 이름 하나로 올림).
- 말뭉치 폴더가 있으면 표본이 없을 때 지금처럼 실패한다. 폴더 자체가 없을 때만 건너뛴다. 기본값은 없는 경로(`/nonexistent/REA_HWP_CORPUS-unset`)다.
- 표시 대상은 고치기 전에 `REA_HWP_CORPUS`를 없는 경로로 주고 전체를 돌려 실패·오류가 난 시험 함수 목록(46개 파일)에서 정했다. 모듈의 시험이 모두 실패했으면 `pytestmark`, 아니면 함수마다 표시를 달았다.
- 환경 변수가 없을 때만 따로 건너뛰던 세 곳(`test_bench_run.py`, `test_reference.py`, `test_req_qa_022_external_root_verify.py`)은 표시로 바꿨다. 말뭉치가 없으면 손으로 만든 바이트로 대신하는 두 곳(`test_req_eng_002_signature.py`, `test_req_eng_005_encrypted.py`)은 그대로 두었다.

### D14 순서 의존

원인은 `docengine.bench.browser.Browser.__enter__`였다. `launch`가 실패하면 `with` 블록의 `__exit__`가 불리지 않아 playwright가 멈추지 않고, playwright의 asyncio 루프가 실행 중으로 남았다. 그래서 다음 시험의 Sync API 호출이 「asyncio 루프 안에서 Sync API」 오류로 바뀌었다. `DOCENGINE_CHROMIUM`을 없는 경로로 주고 `tests/bench/test_browser.py`를 돌려 재현했다(첫 시험 실행 파일 없음, 둘째 시험 Sync API 오류). `launch`가 실패하면 playwright를 멈추고 다시 올리게 고쳤다. 이 파일은 고칠 파일 목록 밖(`src/docengine/bench`)이지만 결함의 원인이라 고쳤다.

### D15 라이선스

`THIRD_PARTY.md`에 설치 묶음별 전이 의존 32개의 라이선스를 `importlib.metadata`에서 읽은 그대로 적었다. 새 의존이 생기면 시험이 표에 없는 이름을 알린다(이름만 보고 판·라이선스 값은 보지 않는다). 메타데이터에 라이선스가 없는 pymupdf-layout·pymupdf4llm(점수판 전용), OCR 모델 가중치, VLM 모델 가중치, LibreOffice Docker 이미지, 글꼴은 「확인하지 못함」으로 적었다. `NOTICE`와 `README.md`는 이 목록을 가리킨다.

### D12 운영체제 메모리 상한(미룸)

- 판단: 이 노드에서 고치지 않는다.
- 이유 1: hwp의 문제는 rea-hwp가 파일을 다 푼 뒤에 docengine이 기록 수를 세는 것이다. 푸는 도중에 세려면 rea-hwp 안에 세는 지점이 있어야 하고, 이것은 다른 저장소의 일이다.
- 이유 2: 작업 프로세스에 `setrlimit(RLIMIT_AS)`를 걸면 가상 주소 공간을 세므로, onnxruntime·numpy처럼 주소 공간을 미리 크게 잡는 라이브러리가 상한 아래에서도 실패할 수 있다. 형식별 최대 RSS와 가상 크기를 측정하지 않고 값을 정하면 정상 문서를 막는다(추론함, 측정하지 않음). macOS는 `RLIMIT_AS`를 지키지 않고 Windows에는 없다.
- 다시 열 조건: 형식별 최대 가상 크기를 측정해 상한을 정할 수 있을 때, 또는 rea-hwp가 풀린 크기 콜백을 낼 때. 그 전에는 배포 쪽에서 컨테이너 메모리 상한(cgroup)으로 막는 것을 권한다.

### D17 문서마다 프로세스와 조판(미룸)

- 판단: 이 노드에서 고치지 않는다.
- 이유 1: 문서마다 spawn 프로세스를 띄우는 것은 깨진 문서가 호출자를 죽이거나 멈추지 않게 하는 격리(REQ-NFR-004, 문서 사이의 독립)를 위한 설계다. 상주 작업 프로세스를 재사용하면 고정 비용(리뷰 측정 6바이트 txt 0.26~0.79초)은 줄지만, 앞 문서가 남긴 메모리·전역 상태가 다음 문서에 닿지 않는다는 것을 따로 보장해야 한다.
- 이유 2: 리뷰가 적었듯 agent-w 적재 시간에서 파싱이 차지하는 몫을 모른다. 그 몫이 작으면 두세 배 차이가 적재 시간에 거의 드러나지 않는다.
- 다시 열 조건: 적재 시간 중 파싱 몫이 측정되었을 때. 그때 (1) N개 문서마다 다시 띄우는 작업 프로세스 풀, (2) 쪽 보기가 필요 없는 호출에서 조판을 건너뛰는 선택지를 같은 문서 묶음으로 비교한다.

## 시험 결과

| 실행 | 커밋 | 결과 |
|---|---|---|
| 고치기 전, 말뭉치 없는 경로(`REA_HWP_CORPUS=/nonexistent/no-corpus`), 이 worktree | 6c62584 | 307 failed, 1611 passed, 6 skipped, 6 errors |
| 고치기 전, 말뭉치 있음, LibreOffice 변수 없음 | 6c62584 | 1924 passed, 6 skipped |
| 고친 뒤, 말뭉치 없는 경로, 이 worktree | 4a77ac8 | 1623 passed, 320 skipped, 실패·오류 0 |
| 고친 뒤, 깨끗한 clone(새 가상환경, `viewer/node_modules`·`data` 없음, `DOCENGINE_CHROMIUM` 없는 경로) | 4a77ac8 | 1617 passed, 326 skipped, 실패·오류 0 |
| 고친 뒤, 말뭉치와 LibreOffice 변수(baseline.md의 전체 명령) | 4a77ac8 | 1943 passed, 건너뜀 0 |
| 고친 뒤, 깨끗한 clone(위와 같은 조건) | 65e8e0e | 1620 passed, 327 skipped, 실패·오류 0 |
| 고친 뒤, 말뭉치와 LibreOffice 변수 | 65e8e0e | 1947 passed, 건너뜀 0 |
| 노드 검사 명령(`REA_HWP_CORPUS=… uv run pytest -q && uv run ruff check src`) | 65e8e0e | 1941 passed, 6 skipped(LibreOffice 변수 시험), ruff 통과 |
| 노드 검사 명령 | d821783 | 1942 passed, 6 skipped, ruff 통과 |
| 검토 뒤(D8 되돌림, hwpx 기록 수 상한), 깨끗한 clone | ca6d7c1 | 1620 passed, 328 skipped, 실패·오류 0 |
| 검토 뒤, 노드 검사 명령 | ca6d7c1 | 1942 passed, 6 skipped(LibreOffice 변수 시험), ruff 통과 |
| 둘째 검토 뒤(hwpx 풀린 XML 바이트 상한), hwpx 시험과 hwp5·hwpx 짝 시험 | 4045e17 | 56 passed |
| 둘째 검토 뒤, 노드 검사 명령 | f40e027 | 1947 passed, 6 skipped(LibreOffice 변수 시험), ruff 통과(9분 37초) |
| 둘째 검토 뒤, 말뭉치와 LibreOffice 변수 | f40e027 | 1953 passed, 건너뜀 0 |
| 둘째 검토 뒤, 말뭉치 없는 경로, 이 worktree | f40e027 | 1631 passed, 322 skipped, 실패·오류 0 |
| hwpx 등록 되돌림 뒤, 노드 검사 명령 | 2535c96 | 1948 passed, 6 skipped(LibreOffice 변수 시험), ruff 통과(9분 11초) |
| hwpx 등록 되돌림 뒤, 말뭉치와 LibreOffice 변수 | 2535c96 | 1954 passed, 건너뜀 0(10분 54초) |
| hwpx 등록 되돌림 뒤, 말뭉치 없는 경로, 이 worktree | 2535c96 | 1632 passed, 322 skipped, 실패·오류 0(3분 58초) |

- 등록 되돌림에서 시험이 하나 늘었다(`test_d3_hwpx_is_not_registered_so_parse_is_missing_component`). `api.parse`로 hwpx를 읽던 시험 네 건(말뭉치 짝을 포함한 D3 셋, D16 풀린 크기 하나)과 폭탄 시험 여섯 건은 지우지 않고 시험 전용 등록부로 부르게 바꿨다. 바뀐 형태에서도 풀린 바이트 세기를 끈 사본에서 `test_d16_section_expanding_past_the_limit_is_limit_exceeded`가 `DID NOT RAISE ParseError`로 실패한다(측정함).

- 건너뜀 수 확인(이 worktree): 320 = LibreOffice 변수 6 + 고치기 전 실패·오류 313 + 새 말뭉치 시험 1. 통과 1,623 = 고치기 전 1,611 + 새 시험 12.
- 깨끗한 clone의 건너뜀(ca6d7c1) 328 = 말뭉치 316, LibreOffice 6, 정의서 평문 2(기존 건너뜀), `viewer/node_modules` 없음 2, chromium 없음 2. 뷰어 시험 16건은 말뭉치 표시로 먼저 건너뛰어 316에 들어 있다.
- 말뭉치 있는 시험 수: 고치기 전 1,930건, ca6d7c1에서 1,948건(새 시험 18건: hwpx 5, D5 3, D6 3, D8 5(실제 hwp 시험이 두 문서로 나뉨), D14 1, D15 1). 표시를 단 시험이 말뭉치가 있는 이 기계에서 건너뛰지 않았다는 것은 LibreOffice 변수 실행의 건너뜀 0으로 확인했다.

## 고친 범위 밖에서 달라진 것

### 청크(D6)

D8을 되돌렸으므로 청크에서 달라지는 것은 D6(상한 위치의 공백에서 자르는 자리)뿐이다. 형식별 표본(H1 548건, docx 36건, pptx 45건, odt·odp 70건, opendataloader-bench pdf 200건)을 읽어, 같은 정본에서 이전 `_hard_cut`과 지금 `_hard_cut`의 청크를 비교했다(측정함, f91f9a6에서 D6 몫만 집계, 결과 `data/bench/review-fixes/final/`, git 밖). 오피스 형식은 `docengine-lo:26.2.6` LibreOffice로 쪽을 만들었다.

- 상한 1,200자: 상한 초과 청크 docx 3 → 0, 나머지 형식은 전후 모두 0. 청크 글이 바뀐 문서는 docx 1건이다.
- 상한 300자: 상한 초과 청크 hwp5 22 → 0, docx 504 → 0, pdf 19 → 0. 청크 글이 바뀐 문서는 hwp5 13건, docx 15건, pdf 16건이다.

쪽 범위가 6c62584와 같은지는 지금 커밋에서 따로 비교했다. 6c62584의 `chunks.py`를 불러 같은 정본에서 두 결과의 `page_start`·`page_end`를 청크마다 맞대었다.

| 표본 | 읽은 문서 | 청크 | 청크 수가 다른 문서 | `page_start`·`page_end`가 다른 청크 | 청크 글이 다른 문서(D6) |
|---|---|---|---|---|---|
| hwp5(H1 548건) | 545(암호 2, 시간 상한 1) | 9,551 | 0 | 0 | 0 |
| docx(36건) | 36 | 9,064 | 0 | 0 | 1 |

측정 커밋은 7425828이고 결과는 `data/bench/review-fixes/revert/same-pages.jsonl`(git 밖)에 있다.

### hwpx(D3)

- 등록한 뒤 되돌렸으므로 등록된 형식과 hwpx의 동작은 6c62584와 같다. 변환 서버 `/v1/health`의 `formats`에 hwpx가 없고, hwpx 변환 요청과 호환 계층의 hwpx 읽기는 `MISSING_COMPONENT`(`FormatNotInstalledError`)로 끝난다.
- README의 읽는 형식 표에서 hwpx 행을 빼고, 표 아래에 hwpx를 읽지 않는다는 문장을 넣었다.
- 평가 묶음 목록(`corpus/manifest`)에는 hwpx 파일이 없어 점수판 값은 바뀌지 않는다. H1의 `hwpx__…` 항목은 모두 .hwp 파일이고, 점수판 러너는 처음부터 hwpx를 「그리지 못한다」로 끝낸다.

### 다른 형식의 표 크기 증폭

셋째 검토의 결함 2는 markdown이 정본 `TableInfo`의 행·열 수만큼 격자를 만드는 데서 왔다. 같은 일이 등록된 형식에서 생기는지 엔진마다 행·열 수의 출처를 코드로 보고, 만들 수 있는 형식은 작은 입력으로 측정했다(2026-11-13, 0ef3252, 주소 공간 상한 3.5GB, 한 번에 하나). `markdown.py`는 다른 노드가 고치고 있어 이 노드에서는 고치지 않았다.

- 격자를 만드는 곳: markdown 기본 방식(`table_style="auto"`)은 병합·칸 안 블록이 없으면 `_plain_grid`로 「칸이 있는 행 수 × `cols`」를, 있으면 HTML 표(칸 수에 비례)를 쓴다. `table_style="flatten"`(명령줄 `docengine md --table-style flatten`)은 `_flattened_grid`로 `rows × cols` 전체를 만든다. 호환 계층 `docparse.read_table_grid`는 조건 없이 `rows × cols` 전체를 만든다. `model.invariant_problems`도 모든 자리를 돌지만 제품 경로에서 부르지 않는다.

| 형식 | 행·열 수의 출처와 빈 자리 | 판단 | 근거 |
|---|---|---|---|
| hwp5 | 표 레코드의 UINT16 행·열 수를 그대로 쓰고 빈 자리를 채움 칸으로 만들지 않는다 | 닿음 | 측정함(아래) |
| ods | 값 칸의 최소·최대 위치로 시트 범위를 정하고, 기록 수는 값 칸만 센다. 범위의 빈 자리마다 칸 요소를 만든다 | 닿음(parse 단계) | 측정함(아래) |
| xlsx | 시트 범위 넓이를 기록 상한 60만에 센다 | 닿지 않음 | 측정함: 값 칸 둘(A1, J59000)인 1,380바이트 파일이 OK·호출자 1,439MiB, 전체 범위(XFD1048576) 파일은 `LIMIT_EXCEEDED` |
| docx, pptx(표·차트 표), odt, odp | `rows × cols`를 `require_entry_room`으로 기록 상한에 미리 세고 빈 자리마다 채움 칸을 만든다 | 닿지 않음 | 코드 확인. markdown 격자가 정본의 칸 요소 수를 넘지 않는다 |
| html | 문서 전체 칸 자리를 50만(`_MAX_GRID_SLOTS`)으로 막고 채움 칸을 만든다 | 닿지 않음 | 코드 확인 |
| csv | `행 × 열`을 칸 상한 60만으로 막고 자리마다 칸 요소를 만든다 | 닿지 않음 | 코드 확인 |
| md | markdown-it가 모든 행을 머리 행 폭으로 맞춰 자리마다 칸 요소가 생긴다 | 닿지 않음 | 코드 확인 |
| pdf | 쪽마다 격자 자리를 4만(`_MAX_GRID_POSITIONS`)으로 막고 모든 자리가 칸에 들어간다. 쪽을 넘어 이은 표는 행이 쪽마다 늘어난다 | flatten·`read_table_grid`에서 이은 표가 「쪽 수 × 4만 자리」까지 갈 수 있음 | 추론함, 측정하지 못함. 기본 방식은 병합이 없으면 모든 자리가 칸 요소라 칸 수에 비례한다 |

- hwp5 측정(실제 표본 `table-bug.hwp`에서 병합 칸이 있는 11×5 표 레코드의 행·열 수만 고치고 행 높이 배열을 늘린 사본, 64,000바이트로 원본과 같음):

  | 표 크기 | 경로 | 결과 | 호출자 최대 RSS |
  |---|---|---|---|
  | 4000×4000 | `api.parse` | OK, 그 표의 칸 40개 | 54MiB |
  | 4000×4000 | `to_markdown(table_style="flatten")` | OK, 4,804만 글자 | 450MiB |
  | 10000×10000 | `to_markdown(table_style="flatten")` | OK, 3억 9만 글자 | 2,340MiB |
  | 10000×10000 | `docparse.read_table_grid` | OK, 1억 자리 | 1,583MiB |
  | 5×65535(병합 없는 5행 표) | `to_markdown()` 기본 방식 | OK, 138만 글자 | 63MiB |

  기본 방식은 병합이 있으면 HTML 표로 써서 커지지 않았다. 병합 없는 표는 칸이 있는 행 하나가 65,535자리가 되므로, 칸이 있는 행이 1,100개 안팎인 한 열 표에 열 수 65,535를 적은 hwp5 파일이면 기본 방식으로도 2GiB를 넘는다고 추론한다(자리당 약 29바이트, 측정하지 못함). 행·열 수가 UINT16이라 한 표의 상한은 약 43억 자리다.
- ods 측정(값 칸이 A1과 오른쪽 아래 끝 두 개뿐이고, 사이를 빈 행·빈 칸 반복으로 채운 파일): 2000×100 호출자 513MiB, 4000×100 978MiB, 8000×100 1,904MiB, 10000×100(756바이트) `api.parse` OK·칸 요소 100만 개·호출자 2,356MiB·엔진 1,330MiB였다. A1 하나가 20000×1000을 병합한 778바이트 파일은 정본 칸이 하나지만 엔진이 덮인 자리 집합을 만들며 3,268MiB를 썼다. 둘 다 markdown이 아니라 parse 단계에서 TH-61을 넘는다. 이 노드는 odf·`grid_model.py`를 바꾸지 않았으므로 6c62584부터 있던 문제다(코드 비교로 추론함, 6c62584에서 실행하지 않음).
- 재현 생성기: `gen_hwp_wide.py`(hwp5 표 레코드 고치기), `gen_ods.py`, `gen_xlsx.py`. 결함 보고 편지에 함께 적었다.

### 시험(D13·D14)

- 말뭉치가 있는 이 기계에서는 시험 수와 결과가 그대로다. 고치기 전 1,930건이 고친 뒤에도 모두 돌고(LibreOffice 변수 실행에서 건너뜀 0), 새 시험 18건이 더해졌다.
- `Browser`는 `launch`가 실패할 때만 동작이 바뀐다(playwright를 멈추고 예외를 다시 올림).
- README 시험 절에, `REA_HWP_CORPUS` 경로를 잘못 적으면 말뭉치 시험이 실패 없이 건너뛰므로 `pytest -rs`로 건너뜀 수를 확인하라는 안내를 더했다.

## 남은 한계

- `viewer/tests/make_fixture.py`(고칠 파일 목록 밖)는 아직 개발 기계의 말뭉치 경로를 기본값으로 둔다. pytest가 이 스크립트를 부르는 뷰어 시험은 말뭉치가 없으면 건너뛰고, 있으면 `REA_HWP_CORPUS`를 넘긴다.
- `tests/acceptance/test_req_eng_017_equation_latex.py`의 KaTeX 시험은 `DOCENGINE_KATEX` 기본값으로 개발 기계의 bun 캐시 경로를 쓴다. 말뭉치 표시로 말뭉치가 없을 때는 건너뛰지만, 말뭉치가 있고 KaTeX가 없는 기계에서는 실패한다. 이번 범위(말뭉치·정답 PDF·npm·브라우저)에 없어 건너뛰기를 더하지 않았다.
- 뷰어 시험은 node playwright 브라우저(chromium·firefox)가 없을 때 건너뛰는 조건이 없다. npm과 `node_modules`가 있으면 돈다.
- hwpx는 읽지 않는다(D3). 다시 등록하기 전에 막아야 할 것은 D3 절에 있다.
- hwp5 표의 행·열 수, ods 시트 범위가 작은 파일로 메모리를 TH-61 넘게 쓰게 한다(「다른 형식의 표 크기 증폭」). 이 노드의 고칠 파일 범위 밖이라 고치지 않았다.
- ZIP 항목 수는 어떤 상한도 세지 않는다. 빈 항목 300만 개짜리 286MB hwpx는 풀린 XML이 232바이트라 상한에 걸리지 않고, `zipfile.ZipFile`이 항목 정보 300만 개를 만들면서 약 1.77GiB를 쓴다(측정함: 파일만 읽은 프로세스 286MiB, `ZipFile`을 연 프로세스 2,057MiB). 같은 비용이 엔진(`read_tree`, 2,098MiB)과 호출자의 형식 판별(`detect`, 2,136MiB)에서 각각 생긴다. 형식 판별은 형식을 알기 전에 ZIP을 열므로 docx·xlsx·pptx·ODF도 같고, 고칠 파일 범위(`src/docengine/engines/hwpx`, `limits.py`) 밖이라 고치지 않았다. 고친다면 ZIP을 열기 전에 끝 레코드(EOCD)의 항목 수를 읽어 상한과 비교하는 검사를 형식 판별에 두는 것이 맞다(추론함).
- hwpx 읽기 코드에서 깊이 2,000 중첩 표는 메모리(엔진 59MiB)가 아니라 파이썬 재귀 한도에 걸려 `ENGINE_CRASH`(`RecursionError`)로 끝난다. 깊이 200까지는 읽힌다(측정함, 등록했던 동안).
- D16 시험의 메모리 값은 이 기계(CPython 3.14.7, expat 2.8.3)에서 잰 값이다. 문서 모델 요소 하나가 호출자에서 쓰는 메모리가 늘면(정본 필드 추가 등) `test_d16_input_filling_both_limits_is_read_within_th61_memory`가 TH-61에 가까워진다.
