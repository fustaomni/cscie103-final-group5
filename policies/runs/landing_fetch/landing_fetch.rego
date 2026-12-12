# policies/runs/landing_fetch/landing_fetch.rego

# METADATA
# title: landing_fetch
# description: A source file lands only after every declared file matches the manifest.
package runs.landing_fetch

import rego.v1

_request := input.landing_fetch

_differs(file) if file.sha256 != file.declared_sha256

_differs(file) if file.size != file.declared_size

_unpinned(reference) if reference.declared_sha256 == null

_unpinned(reference) if reference.declared_size == null

# METADATA
# title: The landing request is supplied, never assumed
# custom:
#   code: ERR_LANDING_FETCH_INPUT_MISSING
deny contains denial if {
	not input.landing_fetch
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "no landing_fetch input: an absent observation would read as cleared to land",
	}
}

# METADATA
# title: The source manifest was read
# custom:
#   code: ERR_LANDING_FETCH_MANIFEST_UNREAD
deny contains denial if {
	_request.manifest_read == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "contracts/source-manifest.toml could not be read: nothing is landed unchecked",
	}
}

# METADATA
# title: The manifest names a Kaggle competition as its source
# custom:
#   code: ERR_LANDING_FETCH_SOURCE_UNSUPPORTED
deny contains denial if {
	_request.manifest_read == true
	_request.competition == null
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "the manifest source is not a Kaggle competition, so nothing can be downloaded",
	}
}

# METADATA
# title: The target's landing folder was resolved
# custom:
#   code: ERR_LANDING_FETCH_LANDING_UNRESOLVED
deny contains denial if {
	_request.landing == null
	target := _request.target
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"the {target} raw volume could not be resolved: nothing is landed",
	}
}

# METADATA
# title: The Kaggle API token is present
# custom:
#   code: ERR_LANDING_FETCH_CREDENTIALS_MISSING
deny contains denial if {
	_request.credentials == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "KAGGLE_API_TOKEN is not set, so the source could not be downloaded",
	}
}

# METADATA
# title: The Kaggle download succeeded
# custom:
#   code: ERR_LANDING_FETCH_DOWNLOAD_FAILED
deny contains denial if {
	download := _request.download
	download.exit_code != 0
	ended := download.ended
	said := download.said
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"the Kaggle CLI failed ({ended}): {said}",
	}
}

# METADATA
# title: Every declared file was downloaded
# custom:
#   code: ERR_LANDING_FETCH_FILE_MISSING
deny contains denial if {
	some file in _request.files
	file.sha256 == null
	name := file.name
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{name} was not downloaded: one missing file lands nothing",
	}
}

# METADATA
# title: The reference manifest was read
# custom:
#   code: ERR_LANDING_FETCH_REFERENCES_UNREAD
deny contains denial if {
	_request.references_read == false
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": "contracts/reference-manifest.toml could not be read: nothing is landed unchecked",
	}
}

# METADATA
# title: Every declared reference is in the archive
# custom:
#   code: ERR_LANDING_FETCH_REFERENCE_MISSING
deny contains denial if {
	some reference in _request.references
	reference.sha256 == null
	name := reference.name
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{name} is a declared reference the download does not hold: nothing is landed",
	}
}

# METADATA
# title: Every declared reference is pinned before it lands
# custom:
#   code: ERR_LANDING_FETCH_REFERENCE_UNPINNED
deny contains denial if {
	some reference in _request.references
	reference.sha256 != null
	_unpinned(reference)
	name := reference.name
	size := reference.size
	sha256 := reference.sha256
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{name} is unpinned: the archive holds {size} bytes, sha256 {sha256}; pin both",
	}
}

# METADATA
# title: Every pinned reference matches its size and SHA-256
# custom:
#   code: ERR_LANDING_FETCH_REFERENCE_CHANGED
deny contains denial if {
	some reference in _request.references
	reference.sha256 != null
	not _unpinned(reference)
	_differs(reference)
	name := reference.name
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{name} differs from its pinned size or SHA-256: nothing is landed",
	}
}

# METADATA
# title: Every declared file matches its size and SHA-256
# custom:
#   code: ERR_LANDING_FETCH_FILE_MISMATCH
deny contains denial if {
	some file in _request.files
	file.sha256 != null
	_differs(file)
	name := file.name
	denial := {
		"code": rego.metadata.rule().custom.code,
		"message": $"{name} differs from its declared size or SHA-256: nothing is landed",
	}
}
