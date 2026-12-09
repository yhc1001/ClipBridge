# ClipBridge v1.6.7 — Windows Caps Lock 표시 반복 개선

메인 PC와 입력을 받는 Windows PC의 Caps Lock 상태가 다를 때, 일반 글자를 입력할 때마다 Caps Lock이 잠깐 바뀌어 화면 표시가 반복될 수 있었습니다. 같은 글자를 Shift 등으로 입력할 수 있으면 받는 PC의 Caps Lock 상태를 유지합니다.

- 이번 수정은 키보드 입력을 **받는 Windows PC**에 적용합니다. UAC 설치형은 MSI로 업데이트하세요.
- Mac과 Linux는 v1.6.6을 사용하세요.

Windows 설치 시험에서 서로 다른 Caps Lock 상태로 대소문자를 번갈아 전달할 때 Caps Lock 신호가 추가로 생성되지 않는 것을 확인했습니다. 실제 Lenovo에서 화면 표시가 사라지는지는 설치 후 확인이 필요합니다.

[Windows 빌드 및 검증](https://github.com/yhc1001/ClipBridge/actions/runs/48191576989)

[사용법](https://github.com/yhc1001/ClipBridge#readme)
