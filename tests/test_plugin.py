from datetime import datetime
from unittest.mock import patch, MagicMock

import pytest
from datacite.errors import DataCiteNotFoundError

from ckan.tests import factories
from ckan.tests.helpers import call_action
from ckanext.doi.model.crud import DOIQuery


@pytest.mark.filterwarnings("ignore::sqlalchemy.exc.SADeprecationWarning")
@pytest.mark.ckan_config("ckan.plugins", "doi")
@pytest.mark.ckan_config("ckanext.doi.prefix", "testing")
@pytest.mark.usefixtures("with_doi_table", "with_plugins")
class TestDOIPlugin:
    def test_after_dataset_create(self):
        # as well as testing the after_dataset_create functionality works on some level,
        # this test is also here to confirm that after_dataset_create is called
        # correctly whether you are on CKAN 2.9 or CKAN 2.10.

        with patch("ckanext.doi.lib.api.DataCiteMDSClient") as mock_client_class:
            # mock the datacite API to make it look like the DOI generated is new
            mock_client = MagicMock(
                metadata_get=MagicMock(side_effect=DataCiteNotFoundError())
            )
            mock_client_class.return_value = mock_client

            # create a new dataset
            dataset = factories.Dataset()

        # check that a DOI is created in the database for this new dataset
        assert DOIQuery.read_package(dataset["id"], create_if_none=False)

    @pytest.mark.ckan_config("ckanext.doi.publisher", "argh!")
    def test_after_dataset_update(self):
        # as well as testing the after_dataset_update functionality works on some level,
        # this test is also here to confirm that after_dataset_update is called
        # correctly whether you are on CKAN 2.9 or CKAN 2.10.

        # the udpate function has flashes in it which we don't care about
        with patch("ckan.plugins.toolkit.h.flash_success"):
            with patch("ckanext.doi.lib.api.DataCiteMDSClient") as mock_client_class:
                # mock the datacite API to make it look like the DOI generated is new
                mock_client = MagicMock(
                    metadata_get=MagicMock(side_effect=DataCiteNotFoundError())
                )
                mock_client_class.return_value = mock_client

                # create a new dataset
                dataset = factories.Dataset(title="test", author="Author, Test")

                # reset our mock
                mock_client.reset()

                # update the dataset's title, this should trigger after_dataset_update
                call_action("package_patch", id=dataset["id"], title="different")

                # check that attempts have been made to mint the DOI
                assert mock_client.metadata_post.called
                assert mock_client.doi_post.called

    @pytest.mark.ckan_config("ckanext.doi.publisher", "argh!")
    @pytest.mark.ckan_config("ckanext.doi.site_url", "http://dois.are.great.org")
    def test_after_dataset_show(self):
        # as well as testing the after_dataset_show functionality works on some level,
        # this test is also here to confirm that after_dataset_show is called correctly
        # whether you are on CKAN 2.9 or CKAN 2.10.

        with patch("ckanext.doi.lib.api.DataCiteMDSClient") as mock_client_class:
            # mock the datacite API to make it look like the DOI generated is new
            mock_client = MagicMock(
                metadata_get=MagicMock(side_effect=DataCiteNotFoundError())
            )
            mock_client_class.return_value = mock_client

            # create a new dataset
            dataset = factories.Dataset()

        doi = DOIQuery.read_package(dataset["id"], create_if_none=False)
        package = call_action("package_show", id=dataset["id"])
        assert package["doi"] == doi.identifier
        assert package["doi_status"] is False
        assert package["domain"] == "dois.are.great.org"
        assert package["doi_date_published"] is None
        assert package["doi_publisher"] == "argh!"

    def test_opt_out_dataset_gets_no_doi(self):
        # a dataset that opts out is created without reserving a DOI and
        # without contacting the DOI service
        with patch("ckanext.doi.lib.api.DataCiteMDSClient") as mock_client_class:
            mock_client = MagicMock(
                metadata_get=MagicMock(side_effect=DataCiteNotFoundError())
            )
            mock_client_class.return_value = mock_client

            dataset = factories.Dataset(
                author="Author, Test",
                extras=[{"key": "doi_opt_out", "value": "true"}],
            )
            call_action("package_patch", id=dataset["id"], title="different")

            assert not mock_client.metadata_post.called
            assert not mock_client.doi_post.called

        assert DOIQuery.read_package(dataset["id"]) is None
        package = call_action("package_show", id=dataset["id"])
        assert "doi" not in package

    def test_opt_out_releases_an_unpublished_doi(self):
        with patch("ckan.plugins.toolkit.h.flash_success"):
            with patch("ckanext.doi.lib.api.DataCiteMDSClient") as mock_client_class:
                mock_client = MagicMock(
                    metadata_get=MagicMock(side_effect=DataCiteNotFoundError())
                )
                mock_client_class.return_value = mock_client
                dataset = factories.Dataset(author="Author, Test")

        doi = DOIQuery.read_package(dataset["id"])
        assert doi is not None
        DOIQuery.update_doi(doi.identifier, published=None)

        with patch("ckanext.doi.lib.api.DataCiteMDSClient") as mock_client_class:
            mock_client = MagicMock()
            mock_client_class.return_value = mock_client
            call_action(
                "package_patch",
                id=dataset["id"],
                extras=[{"key": "doi_opt_out", "value": "true"}],
            )
            assert not mock_client.metadata_post.called

        assert DOIQuery.read_package(dataset["id"]) is None
        assert "doi" not in call_action("package_show", id=dataset["id"])

    def test_opt_out_keeps_a_published_doi(self):
        with patch("ckan.plugins.toolkit.h.flash_success"):
            with patch("ckanext.doi.lib.api.DataCiteMDSClient") as mock_client_class:
                mock_client = MagicMock(
                    metadata_get=MagicMock(side_effect=DataCiteNotFoundError())
                )
                mock_client_class.return_value = mock_client
                dataset = factories.Dataset(author="Author, Test")

        doi = DOIQuery.read_package(dataset["id"])
        DOIQuery.update_doi(doi.identifier, published=datetime(2026, 1, 1))

        call_action(
            "package_patch",
            id=dataset["id"],
            extras=[{"key": "doi_opt_out", "value": "true"}],
        )

        assert DOIQuery.read_package(dataset["id"]).identifier == doi.identifier
        package = call_action("package_show", id=dataset["id"])
        assert package["doi"] == doi.identifier
        assert package["doi_status"] is True


@pytest.mark.parametrize(
    "pkg_dict, expected",
    [
        ({}, False),
        (None, False),
        ({"doi_opt_out": True}, True),
        ({"doi_opt_out": "true"}, True),
        ({"doi_opt_out": "True"}, True),
        ({"doi_opt_out": "false"}, False),
        ({"doi_opt_out": ""}, False),
        ({"extras": [{"key": "doi_opt_out", "value": "true"}]}, True),
        ({"extras": [{"key": "other", "value": "true"}]}, False),
    ],
)
def test_doi_opt_out(pkg_dict, expected):
    from ckanext.doi.lib.helpers import doi_opt_out

    assert doi_opt_out(pkg_dict) is expected
