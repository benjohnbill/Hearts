from tests.C07.fixture import cases


if __name__ == '__main__':
    cases('expired', 'early', 'stop', 'cancel', 'revoke', 'control', 'budget', 'provider_denied',
          'correction', 'conflict', 'unauthorized', 'attendees', 'partial', 'precondition',
          'redirect', 'lost', 'atomic', 'stopped_after_record', 'stale_worker', 'narrow', 'late_scope', 'dependency',
          'late_mail', 'namesakes', 'withdraw_share', 'final_expiry', 'page_stop')
