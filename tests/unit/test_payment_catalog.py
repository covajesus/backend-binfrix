from app.payments.catalog import default_payment_methods, merge_payment_methods


def test_unknown_environment_falls_back_to_sandbox():
    merged = merge_payment_methods(
        {
            "CL": {"webpay": {"enabled": True, "environment": "staging"}},
            "VE": {"zelle": {"enabled": True, "environment": "nope"}},
        }
    )

    assert merged["CL"]["webpay"]["environment"] == "sandbox"
    assert merged["VE"]["zelle"]["environment"] == "sandbox"
    assert merged["VE"]["zelle"]["enabled"] is True


def test_empty_secret_keeps_the_previous_one():
    previous = default_payment_methods()
    previous["VE"]["binance"]["api_secret"] = "keep-me"
    merged = merge_payment_methods(
        {"VE": {"binance": {"enabled": True, "api_secret": ""}}},
        previous,
    )

    assert merged["VE"]["binance"]["api_secret"] == "keep-me"


def test_disabled_methods_stay_off_by_default():
    merged = merge_payment_methods({})

    assert merged["VE"]["zelle"]["enabled"] is False
    assert merged["VE"]["binance"]["enabled"] is False
    assert merged["VE"]["pago_movil"]["enabled"] is False
    assert merged["CO"]["payu"]["enabled"] is False
    assert merged["CO"]["wompi"]["enabled"] is False
    assert merged["CL"]["webpay"]["enabled"] is False


def test_transfer_keeps_account_details():
    merged = merge_payment_methods(
        {
            "CL": {
                "transfer": {
                    "enabled": True,
                    "bank": "BAC",
                    "account_holder": "Comfy",
                    "account_number": "123456789",
                    "account_type": "Ahorro",
                    "identity_number": "0801199912345",
                }
            }
        }
    )

    assert merged["CL"]["transfer"]["account_number"] == "123456789"
    assert merged["CL"]["transfer"]["bank"] == "BAC"


def test_honduras_keeps_transfer_as_the_only_method():
    merged = merge_payment_methods(
        {
            "CL": {
                "transfer": {
                    "enabled": True,
                    "bank": "BAC",
                    "account_holder": "Comfy",
                    "account_number": "123456789",
                    "account_type": "Ahorro",
                    "identity_number": "0801199912345",
                }
            }
        }
    )

    assert list(merged["HN"].keys()) == ["transfer"]
    assert merged["HN"]["transfer"]["enabled"] is True
    assert merged["HN"]["transfer"]["account_number"] == "123456789"
    assert merged["HN"]["transfer"]["bank"] == "BAC"
    assert merged["HN"]["transfer"]["accounts"][0]["account_number"] == "123456789"


def test_transfer_keeps_every_saved_account():
    merged = merge_payment_methods(
        {
            "HN": {
                "transfer": {
                    "enabled": True,
                    "accounts": [
                        {
                            "bank": "BAC Credomatic",
                            "account_holder": "Yankel Fernandez",
                            "account_number": "111",
                        },
                        {
                            "bank": "Banco Atlántida",
                            "account_holder": "Yankel Fernandez",
                            "account_number": "222",
                        },
                    ],
                }
            }
        }
    )

    transfer = merged["HN"]["transfer"]
    assert transfer["bank"] == "BAC Credomatic"
    assert transfer["account_number"] == "111"
    assert [row["account_number"] for row in transfer["accounts"]] == ["111", "222"]
