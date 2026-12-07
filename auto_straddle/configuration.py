"""Module providing a function for main function """

# pylint: disable=W1203
# pylint: disable=W0718
# pylint: disable=C0301
# pylint: disable=C0116
# pylint: disable=C0115
# pylint: disable=C0103
# pylint: disable=W0105
# pylint: disable=C0200
# pylint: disable=C0413
# pylint: disable=W0718

import pandas as pd

class ConfigurationLoader:
    configuration = None

    @staticmethod
    def load_configuration():
        url = "https://docs.google.com/spreadsheets/d/1tnhRzz2WH-Uk0maxO6EOB5g0z8GhC2ROqbDp7Zsoj1A/export?format=csv"
        df = pd.read_csv(url)

        # Convert the dataframe to a dictionary
        #ConfigurationLoader.configuration = account_details.to_dict('split')
        ConfigurationLoader.configuration = {k: ConfigurationLoader._to_number(v) for k, v in df.values}

    @staticmethod
    def _to_number(value):
        # one text value (e.g. hardstop TRUE/FALSE) makes pandas read the whole column as str
        for cast in (int, float):
            try:
                return cast(value)
            except (TypeError, ValueError):
                pass
        return value

    @staticmethod
    def get_configuration():
        if ConfigurationLoader.configuration is None:
            ConfigurationLoader.load_configuration()

        return ConfigurationLoader.configuration

    @staticmethod
    def is_hard_stop():
        # hardstop TRUE in the config sheet: exits only, no new entries (read once at startup)
        return str(ConfigurationLoader.get_configuration().get("hardstop", "FALSE")).strip().upper() == "TRUE"

'''
# Test the ConfigurationLoader class
if __name__ == "__main__":
    #configuration_data = ConfigurationLoader.get_configuration()
    #print(configuration_data)
    #print(configuration_data['deepti_telegram'])
    print(ConfigurationLoader.get_configuration()['deepti_telegram'])
'''
