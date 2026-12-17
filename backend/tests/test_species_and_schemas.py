import pytest
from pydantic import ValidationError

from core.species import (
    MODEL_SPECIES,
    UnsupportedSpeciesError,
    normalize_species,
    normalize_species_list,
    species_display_name,
)
from schemas.prediction import BatchPredictionRequest, PredictionRequest
from schemas.user import UserCreate, validate_password, validate_username


def _request(**overrides):
    data = {
        "diabetes": 0,
        "hypertension": 0,
        "hospital_before": 0,
        "infection_freq": 0,
        "age": 45,
        "gender": 1,
        "month": 6,
        "souches": "Escherichia coli",
    }
    data.update(overrides)
    return data


class TestSpeciesNormalization:
    @pytest.mark.parametrize("species", MODEL_SPECIES)
    def test_all_model_categories_are_accepted_case_insensitively(self, species):
        assert normalize_species(species) == species
        assert normalize_species(species.upper()) == species
        assert normalize_species(f"  {species.title()}  ") == species

    @pytest.mark.parametrize(
        "alias,expected",
        [
            ("E. coli", "escherichia coli"),
            ("e.coli", "escherichia coli"),
            ("K. pneumoniae", "klebsiella pneumoniae"),
            ("P. aeruginosa", "pseudomonas aeruginosa"),
            ("A. baumannii", "acinetobacter baumannii"),
            ("P. mirabilis", "proteus mirabilis"),
            ("S. marcescens", "serratia marcescens"),
            ("Citrobacter spp.", "citrobacter spp"),
            ("Enterobacteria spp.", "enterobacteria spp"),
            ("Morganela morganii", "morganella morganii"),
        ],
    )
    def test_explicit_aliases(self, alias, expected):
        assert normalize_species(alias) == expected

    @pytest.mark.parametrize("bad", ["", "   ", "nan", "NaN", "none", "null", "E. faecalis", "Salmonella"])
    def test_invalid_species_are_rejected(self, bad):
        with pytest.raises(UnsupportedSpeciesError):
            normalize_species(bad)

    def test_non_string_rejected(self):
        with pytest.raises(UnsupportedSpeciesError):
            normalize_species(None)  # type: ignore[arg-type]

    def test_nan_placeholder_is_not_a_model_species(self):
        assert "nan" not in MODEL_SPECIES

    def test_list_normalization_dedupes_and_preserves_order(self):
        assert normalize_species_list(
            ["Klebsiella pneumoniae", "E. coli", "escherichia coli", "Proteus mirabilis"]
        ) == ["klebsiella pneumoniae", "escherichia coli", "proteus mirabilis"]

    def test_display_name(self):
        assert species_display_name("escherichia coli") == "Escherichia coli"
        assert species_display_name("unknown") == "unknown"


class TestPredictionSchemas:
    def test_request_normalizes_species(self):
        req = PredictionRequest(**_request(souches="E. COLI"))
        assert req.souches == "escherichia coli"

    def test_request_rejects_unsupported_species(self):
        with pytest.raises(ValidationError):
            PredictionRequest(**_request(souches="Vibrio cholerae"))

    @pytest.mark.parametrize("field", ["diabetes", "hypertension", "hospital_before", "gender"])
    @pytest.mark.parametrize("value", [True, False, 1.0, "1"])
    def test_strict_binary_fields_reject_bool_float_string(self, field, value):
        with pytest.raises(ValidationError):
            PredictionRequest(**_request(**{field: value}))

    @pytest.mark.parametrize(
        "field,value",
        [
            ("age", -1),
            ("age", 121),
            ("age", 45.0),
            ("age", "45"),
            ("month", 0),
            ("month", 13),
            ("infection_freq", -1),
            ("infection_freq", 51),
            ("infection_freq", True),
        ],
    )
    def test_numeric_validation(self, field, value):
        with pytest.raises(ValidationError):
            PredictionRequest(**_request(**{field: value}))

    def test_batch_normalizes_dedupes_and_rejects_empty(self):
        req = BatchPredictionRequest(
            diabetes=0,
            hypertension=0,
            hospital_before=0,
            infection_freq=0,
            age=45,
            gender=1,
            month=6,
            souches_list=["E. coli", "Klebsiella pneumoniae", "escherichia coli"],
        )
        assert req.souches_list == ["escherichia coli", "klebsiella pneumoniae"]

        with pytest.raises(ValidationError):
            BatchPredictionRequest(
                diabetes=0,
                hypertension=0,
                hospital_before=0,
                infection_freq=0,
                age=45,
                gender=1,
                month=6,
                souches_list=[],
            )

    def test_batch_rejects_one_bad_species(self):
        with pytest.raises(ValidationError):
            BatchPredictionRequest(
                diabetes=0,
                hypertension=0,
                hospital_before=0,
                infection_freq=0,
                age=45,
                gender=1,
                month=6,
                souches_list=["escherichia coli", "not a bacterium"],
            )


class TestUserValidation:
    def test_username_is_trimmed_and_length_checked(self):
        assert validate_username("  dr.smith  ") == "dr.smith"
        with pytest.raises(ValueError):
            validate_username("ab")
        with pytest.raises(ValueError):
            validate_username("a" * 101)

    def test_password_rules(self):
        assert validate_password("secret12") == "secret12"
        for bad in ["", "   ", "12345"]:
            with pytest.raises(ValueError):
                validate_password(bad)
        # 37 x 'é' = 74 UTF-8 bytes, although only 37 characters.
        with pytest.raises(ValueError):
            validate_password("é" * 37)
        assert validate_password("a" * 72) == "a" * 72

    def test_user_create_rejects_long_password(self):
        with pytest.raises(ValidationError):
            UserCreate(username="dr.smith", password="é" * 37)
