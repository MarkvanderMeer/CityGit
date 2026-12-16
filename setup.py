from setuptools import setup

setup(
    name='cjv',
    version='0.2',
    py_modules=[
        'cjv',
        'cjv_commands',
        ],
    packages=[
        'cityjson',
        'helper_functions'
    ],
    install_requires=[
        'Click',
        'colorama',
        'networkx',
        'deepdiff',
        'rich'
    ],
    entry_points='''
        [console_scripts]
        cjv=cjv:cli
    '''
)
