from setuptools import find_packages, setup

setup(
    name="iptv-scraper",
    version="1.0.0",
    description="Compila, filtra y valida listas de canales en abierto",
    packages=find_packages(),
    python_requires=">=3.8",
    entry_points={"console_scripts": ["iptv-scraper=iptv_scraper.cli:main"]},
)
