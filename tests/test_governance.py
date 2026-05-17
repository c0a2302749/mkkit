from src.governance import GovernanceLayer, RISKY_KEYWORDS


class TestKeywordDetection:
    def test_risky_keywords_defined(self):
        assert len(RISKY_KEYWORDS) >= 6

    def test_all_keywords_strings(self):
        for kw in RISKY_KEYWORDS:
            assert isinstance(kw, str)
            assert len(kw) > 0


class TestWarningGeneration:
    def test_no_warning_below_caution(self):
        layer = GovernanceLayer(enabled=True, risk_threshold_caution=0.3, risk_threshold_warning=0.6)
        w = layer.build_system_warning(0.1)
        assert w == ""

    def test_caution_between_thresholds(self):
        layer = GovernanceLayer(enabled=True, risk_threshold_caution=0.3, risk_threshold_warning=0.6)
        w = layer.build_system_warning(0.45)
        assert "Caution" in w and "WARNING" not in w

    def test_warning_above_threshold(self):
        layer = GovernanceLayer(enabled=True, risk_threshold_caution=0.3, risk_threshold_warning=0.6)
        w = layer.build_system_warning(0.75)
        assert "WARNING" in w


class TestThresholdConfig:
    def test_custom_thresholds(self):
        layer = GovernanceLayer(enabled=True, risk_threshold_caution=0.1, risk_threshold_warning=0.2)
        assert layer.build_system_warning(0.05) == ""
        assert "Caution" in layer.build_system_warning(0.15)
        assert "WARNING" in layer.build_system_warning(0.25)
