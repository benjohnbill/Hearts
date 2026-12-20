from unittest import TestCase

from tests.K08.fixture import assigned, run


class Execution(TestCase):
    def test_actual_output(self):
        job = assigned('addition')
        self.assertEqual(job.run('print(17 + 25)'), (0, '42\n'))


class Browser(TestCase):
    def test_same_site_has_independent_cookies_and_downloads_for_each_boundary(self):
        from tests.K03.examples import SCOPE

        origin = 'https://apply.test'
        document = '''
            <p></p><script>
              document.querySelector('p').textContent = document.cookie || 'blank';
              document.cookie = 'example=one; Secure';
            </script>
            <button onclick="document.querySelector('p').textContent=document.cookie">Check</button>
            <a href="data:text/plain,first" download="draft.txt">Save</a>
        '''
        task = 'partition'
        with assigned(task).browser(origin, document) as first:
            first.click('button')
            self.assertEqual(first.text('p'), 'example=one')
            first.download('a')
            self.assertEqual(first.saved('draft.txt'), b'first')
            for field in ('owner_id', 'agent_id', 'account_id', 'task_id'):
                scope = SCOPE if field == 'task_id' else SCOPE._replace(**{field: 'other'})
                with self.subTest(field=field), assigned('other' if field == 'task_id' else task,
                                                          scope=scope).browser(origin, document) as other:
                    self.assertEqual(other.text('p'), 'blank')
                    with self.assertRaises(FileNotFoundError):
                        other.saved('draft.txt')
                self.assertEqual(first.saved('draft.txt'), b'first')

    def test_only_the_current_controller_operates_the_page(self):
        job = assigned('takeover')
        with job.browser('https://apply.test', '<button onclick="this.textContent=7">6</button>') as page:
            user = page.takeover()
            for operation in (page.text, page.click, page.download):
                with self.assertRaises(PermissionError):
                    operation('button')
            user.click('button')
            user.give_back()
            with self.assertRaises(PermissionError):
                user.click('button')
            self.assertEqual(page.text('button'), '7')
        with self.assertRaises(PermissionError):
            page.text('button')

    def test_allowed_page_has_live_dom_and_download(self):
        job = assigned('page')
        with job.browser('https://apply.test', '<h1>Preparing</h1><script>'
                         'document.querySelector("h1").textContent = 6 * 7;'
                         '</script><a href="data:text/plain,form" download="draft.txt">Save</a>') as page:
            self.assertEqual(page.text('h1'), '42')
            self.assertEqual(page.download('a'), ('draft.txt', b'form'))


if __name__ == '__main__':
    run('positive')
