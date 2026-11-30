from setuptools import find_packages, setup

setup(
    name="pvnxt_support",
    version="0.1.0",
    description="PVNXT guest support integration for Frappe Helpdesk",
    author="Terranxt",
    packages=find_packages(),
    package_data={"pvnxt_support": ["public/**/*"]},
    zip_safe=False,
    include_package_data=True,
    license="MIT",
)
