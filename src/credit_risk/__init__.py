"""Pure Python logic for the credit risk lakehouse.

Everything here works on pandas DataFrames so it can be tested locally
without Spark or a Databricks workspace. The notebooks read and write
Delta tables with Spark and call these functions in between.
"""
