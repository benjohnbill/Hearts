from tests.K03.fixture import cluster, compose


if __name__ == '__main__':
    with cluster():
        compose('run', '--no-deps', '--rm', '-T', 'api', 'python', '-m', 'tests.K06.scenarios', 'positive')
