import json


def test_weather_tool_parses(monkeypatch):
    from jarvis.tools import weather as w
    sample = {
        "current_condition": [{"temp_C": "27", "FeelsLikeC": "27",
                               "weatherDesc": [{"value": "Sunny"}],
                               "humidity": "50", "windspeedKmph": "10"}],
        "weather": [{"maxtempC": "35", "mintempC": "25"}],
    }

    class FakeResp:
        def read(self): return json.dumps(sample).encode()
        def __enter__(self): return self
        def __exit__(self, *a): return False

    monkeypatch.setattr(w.urllib.request, "urlopen",
                        lambda req, timeout=12: FakeResp())
    r = w.WeatherTool().run({"city": "Hyderabad"})
    assert r.ok and "27°C" in r.output and "Sunny" in r.output and "25–35°C" in r.output


def test_weather_tool_no_city():
    from jarvis.tools.weather import WeatherTool
    assert WeatherTool().run({"city": ""}).ok is False
