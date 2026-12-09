"""Synchronize Windows Caps Lock at screen entry and preserve it while typing."""
from pathlib import Path


def apply(source: Path):
    library = source / "src/lib"
    changes = {
        "deskflow/Computer.cpp": [
            ("""  if (m_entered) {
    LOG_WARN("computer already entered");
  }

  // now on computer""",
             """  const bool alreadyEntered = m_entered;
  if (alreadyEntered) {
    LOG_WARN("computer already entered");
  }

  // now on computer"""),
            ("  } else {\n    enterSecondary(toggleMask);",
             "  } else if (!alreadyEntered) {\n    enterSecondary(toggleMask);"),
            ("""void Computer::enterSecondary(KeyModifierMask) const
{
  // do nothing
}""",
             """void Computer::enterSecondary(KeyModifierMask toggleMask) const
{
  m_computer->syncCapsLockOnEntry((toggleMask & KeyModifierCapsLock) != 0);
}"""),
        ],
        "deskflow/IPlatformComputer.h": [
            ("  virtual void enter() = 0;",
             """  virtual void enter() = 0;

  virtual void syncCapsLockOnEntry(bool) {}"""),
        ],
        "platform/MSWindowsComputer.h": [
            ("  void enter() override;",
             "  void enter() override;\n  void syncCapsLockOnEntry(bool enabled) override;"),
        ],
        "platform/MSWindowsComputer.cpp": [
            ("bool MSWindowsComputer::canLeave()",
             """void MSWindowsComputer::syncCapsLockOnEntry(bool enabled)
{
  // Refresh from the thread on the active Windows desktop. The local
  // keyboard may have changed Caps Lock since the last screen visit.
  updateKeys();
  m_keyState->syncCapsLock(enabled);
}

bool MSWindowsComputer::canLeave()"""),
        ],
        "deskflow/KeyState.h": [
            ("  void updateKeyState() override;",
             "  void updateKeyState() override;\n  void syncCapsLock(bool enabled);"),
        ],
        "deskflow/KeyState.cpp": [
            ("void KeyState::setHalfDuplexMask(KeyModifierMask mask)",
             """void KeyState::syncCapsLock(bool enabled)
{
  if (((m_mask & KeyModifierCapsLock) != 0) == enabled) {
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
