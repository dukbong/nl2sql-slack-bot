#!/usr/bin/env python3
"""Text utility functions for cleaning and normalizing text."""

import re


def clean_escape_sequences(text: str) -> str:
    """
    Remove literal escape sequences from text.

    Claude CLI sometimes outputs literal backslash sequences like \n, \t, \r
    instead of actual whitespace. This function converts them to spaces.

    Args:
        text: Text that may contain literal escape sequences

    Returns:
        Cleaned text with escape sequences replaced by spaces
    """
    # Replace common literal escape sequences with spaces
    # Pattern matches: \n, \t, \r, \f, \v, \\
    cleaned = re.sub(r'\\[ntrfv\\]', ' ', text)

    # Normalize multiple consecutive spaces
    cleaned = re.sub(r'\s+', ' ', cleaned)

    return cleaned.strip()
