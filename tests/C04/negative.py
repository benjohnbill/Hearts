from tests.C04.fixture import cases


if __name__ == '__main__':
    cases('invalid', 'auth', 'race', 'older', 'revoked', 'expired', 'forgotten', 'edit_later',
          'regrant', 'replacement')
