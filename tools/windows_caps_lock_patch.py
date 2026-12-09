"""Synchronize Windows Caps Lock at screen entry and preserve it while typing."""
from pathlib import Path


def apply(source: Path):
    library = source / "src/lib"
    changes = {
        "deskflow/Computer.cpp": [
            ("KeyModifierMask Computer::pollActiveModifiers() const",
             """KeyModifierMask Computer::screenEntryModifiers() const
{
  return m_computer->screenEntryModifiers();
}

KeyModifierMask Computer::pollActiveModifiers() const"""),
            ("""void Computer::enterSecondary(KeyModifierMask) const
{
  // do nothing
}""",
             """void Computer::enterSecondary(KeyModifierMask toggleMask) const
{
  m_computer->syncCapsLockOnEntry((toggleMask & KeyModifierCapsLock) != 0);
}"""),
        ],
        "deskflow/Computer.h": [
            ("  KeyModifierMask pollActiveModifiers() const;",
             "  KeyModifierMask pollActiveModifiers() const;\n  KeyModifierMask screenEntryModifiers() const;"),
        ],
        "deskflow/IPlatformComputer.h": [
            ("  virtual void enter() = 0;",
             """  virtual void enter() = 0;

  virtual void syncCapsLockOnEntry(bool) {}
  virtual KeyModifierMask screenEntryModifiers() const { return pollActiveModifiers(); }"""),
        ],
        "server/PrimaryClient.h": [
            ("  virtual KeyModifierMask getToggleMask() const;",
             "  virtual KeyModifierMask getToggleMask() const;\n  KeyModifierMask screenEntryModifiers() const;"),
        ],
        "server/PrimaryClient.cpp": [
            ("bool PrimaryClient::isLockedToComputer() const",
             """KeyModifierMask PrimaryClient::screenEntryModifiers() const
{
  return m_computer->screenEntryModifiers();
}

bool PrimaryClient::isLockedToComputer() const"""),
        ],
        "server/Server.cpp": [
            ("  if (m_active != dst) {\n    // leave active computer",
             """  if (m_active != dst) {
    // Read the primary's Caps Lock before leaving can move keyboard focus.
    const auto entryModifiers = dst != m_primaryClient ? m_primaryClient->screenEntryModifiers() : 0u;
    // leave active computer"""),
            ("    m_active->enter(x, y, m_seqNum, m_primaryClient->getToggleMask(), forScreensaver);",
             """    const auto mask = dst != m_primaryClient ? entryModifiers : m_primaryClient->getToggleMask();
    m_active->enter(x, y, m_seqNum, mask, forScreensaver);"""),
        ],
        "platform/MSWindowsComputer.h": [
            ("  void enter() override;",
             "  void enter() override;\n  void syncCapsLockOnEntry(bool enabled) override;\n  KeyModifierMask screenEntryModifiers() const override;"),
        ],
        "platform/MSWindowsComputer.cpp": [
            ("bool MSWindowsComputer::canLeave()",
             """void MSWindowsComputer::syncCapsLockOnEntry(bool enabled)
{
  const int localCaps = m_desks->readCapsLock();
  if (localCaps >= 0) {
    m_keyState->syncCapsLock(localCaps != 0, enabled);
  }
}

KeyModifierMask MSWindowsComputer::screenEntryModifiers() const
{
  const auto modifiers = pollActiveModifiers();
  const int localCaps = m_desks->readCapsLock();
  if (localCaps < 0) {
    return modifiers;
  }
  return (modifiers & ~KeyModifierCapsLock) | (localCaps ? KeyModifierCapsLock : 0u);
}

bool MSWindowsComputer::canLeave()"""),
        ],
        "platform/MSWindowsDesks.h": [
            ("  void getCursorPos(int32_t &x, int32_t &y) const;",
             "  void getCursorPos(int32_t &x, int32_t &y) const;\n  int readCapsLock() const;"),
        ],
        "platform/MSWindowsDesks.cpp": [
            ("#define DESKFLOW_MSG_FAKE_INPUT DESKFLOW_HOOK_LAST_MSG + 12",
             """#define DESKFLOW_MSG_FAKE_INPUT DESKFLOW_HOOK_LAST_MSG + 12
// Pointer to the Caps Lock result on the calling thread's stack.
#define CLIPBRIDGE_MSG_READ_CAPS_LOCK DESKFLOW_HOOK_LAST_MSG + 13"""),
            ("void MSWindowsDesks::fakeKeyEvent(WORD virtualKey, WORD scanCode, DWORD flags, bool /*isAutoRepeat*/) const",
             """int MSWindowsDesks::readCapsLock() const
{
  int enabled = -1;
  sendMessage(CLIPBRIDGE_MSG_READ_CAPS_LOCK, reinterpret_cast<WPARAM>(&enabled), 0);
  return enabled;
}

void MSWindowsDesks::fakeKeyEvent(WORD virtualKey, WORD scanCode, DWORD flags, bool /*isAutoRepeat*/) const"""),
            ("    case DESKFLOW_MSG_SYNC_KEYS:\n      m_updateKeys->run();",
             """    case CLIPBRIDGE_MSG_READ_CAPS_LOCK: {
      // Refresh the keyboard state of this desktop's message queue even if
      // another application's window owns keyboard focus.
      GetKeyState(VK_CAPITAL);
      MSG pending;
      PeekMessage(&pending, nullptr, WM_KEYFIRST, WM_KEYLAST, PM_NOREMOVE);
      *reinterpret_cast<int *>(msg.wParam) = GetKeyState(VK_CAPITAL) & 1;
      break;
    }

    case DESKFLOW_MSG_SYNC_KEYS:
      m_updateKeys->run();"""),
        ],
        "deskflow/KeyState.h": [
            ("  void updateKeyState() override;",
             "  void updateKeyState() override;\n  void syncCapsLock(bool current, bool enabled);"),
        ],
        "deskflow/KeyState.cpp": [
            ("void KeyState::setHalfDuplexMask(KeyModifierMask mask)",
             """void KeyState::syncCapsLock(bool current, bool enabled)
{
  // Correct only the Caps Lock shadow. Preserve other modifiers and
  // tracked key releases if the Windows desktop is already active.
  if (((m_mask & KeyModifierCapsLock) != 0) != current) {
    Keystrokes discarded;
    const auto action = current ? kKeySetModifiers : kKeyClearModifiers;
    m_keyMap.mapKey(discarded, action, pollActiveGroup(), m_activeModifiers, m_mask, KeyModifierCapsLock, false, {});
  }
  if (current == enabled) {
    return;
  }

  Keystrokes keys;
  const auto action = enabled ? kKeySetModifiers : kKeyClearModifiers;
  // The modifier mapper makes a complete tap and updates its shadow state.
  // Do not track the toggle as a held or remotely owned key.
  if (m_keyMap.mapKey(keys, action, pollActiveGroup(), m_activeModifiers, m_mask, KeyModifierCapsLock, false, {})) {
    fakeKeys(keys, 1);
  }
}

void KeyState::setHalfDuplexMask(KeyModifierMask mask)"""),
        ],
        "deskflow/KeyMap.h": [
            ("findBestKey(const KeyEntryList &entryList, KeyModifierMask desiredState) const",
             "findBestKey(const KeyEntryList &entryList, KeyModifierMask desiredState, bool preserveCapsLock = false) const"),
            ("getKeyItemList(const KeyGroupTable &keyGroupTable, int32_t group, KeyModifierMask desiredMask) const",
             "getKeyItemList(const KeyGroupTable &keyGroupTable, int32_t group, KeyModifierMask desiredMask, KeyModifierMask currentState) const"),
        ],
        "deskflow/KeyMap.cpp": [
            ("KeyMap::getKeyItemList(const KeyMap::KeyGroupTable &keyGroupTable, int32_t group, KeyModifierMask desiredMask) const",
             "KeyMap::getKeyItemList(const KeyMap::KeyGroupTable &keyGroupTable, int32_t group, KeyModifierMask desiredMask, KeyModifierMask currentState) const"),
            ("    auto keyIndex = findBestKey(keyGroupTable[effectiveGroup], desiredMask);",
             """    const auto &entries = keyGroupTable[effectiveGroup];
    int32_t keyIndex = -1;
    if (deskflow::platform::isWindows()) {
      const auto localCaps = (desiredMask & ~KeyModifierCapsLock) | (currentState & KeyModifierCapsLock);
      keyIndex = findBestKey(entries, localCaps, true);
    }
    if (keyIndex == -1) {
      keyIndex = findBestKey(entries, desiredMask);
    }"""),
            ("getKeyItemList(i->second, getLanguageGroupID(group, lang), desiredMask)",
             "getKeyItemList(i->second, getLanguageGroupID(group, lang), desiredMask, currentState)"),
            ("""  // add each key
  for (auto &item : *itemList) {""",
             """  // The sender's Caps Lock state helped identify the character. Do not
  // toggle the receiver's Caps Lock merely to copy that modifier state.
  if (deskflow::platform::isWindows()) {
    desiredMask = (desiredMask & ~KeyModifierCapsLock) | (currentState & KeyModifierCapsLock);
  }

  // add each key
  for (auto &item : *itemList) {"""),
            ("""int32_t KeyMap::findBestKey(const KeyEntryList &entryList, KeyModifierMask desiredState) const
{
  // check for an item that can accommodate""",
             """int32_t KeyMap::findBestKey(const KeyEntryList &entryList, KeyModifierMask desiredState, bool preserveCapsLock) const
{
  const auto needsCapsToggle = [&](const KeyItemList &sequence) {
    return preserveCapsLock && std::any_of(sequence.begin(), sequence.end(), [&](const KeyItem &key) {
      return (key.m_sensitive & (key.m_required ^ desiredState) & KeyModifierCapsLock) != 0;
    });
  };

  // check for an item that can accommodate"""),
            ("""    const KeyItem &item = entryList[i].back();
    if ((item.m_required & desiredState)""",
             """    if (needsCapsToggle(entryList[i])) {
      continue;
    }
    const KeyItem &item = entryList[i].back();
    if ((item.m_required & desiredState)"""),
            ("""    const KeyItem &item = entryList[i].back();
    KeyModifierMask change""",
             """    if (needsCapsToggle(entryList[i])) {
      continue;
    }
    const KeyItem &item = entryList[i].back();
    KeyModifierMask change"""),
        ],
    }
    for name, replacements in changes.items():
        path = library / name
        original = path.read_text(encoding="utf-8")
        text = original
        for before, after in replacements:
            occurrences = text.count(after)
            if occurrences == 1:
                continue
            if occurrences or text.count(before) != 1:
                raise ValueError(f"Unexpected Deskflow Caps Lock source: {name}")
            text = text.replace(before, after, 1)
        if text != original:
            path.write_text(text, encoding="utf-8", newline="\n")
