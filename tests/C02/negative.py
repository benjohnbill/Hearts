from tests.C02.fixture import cases


if __name__ == '__main__':
    cases({'calendar_failure': 3, 'mail_failure': 4, 'stale': 6, 'withdrawn': 4,
           'forgotten': 4, 'unrelated': 4, 'quoted': 4, 'changed_checkpoint': 5,
           'overlap': 4, 'refusal': 2, 'abandoned': 2, 'forgotten_before_apply': 4})
