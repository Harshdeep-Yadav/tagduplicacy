import re
from .models import TagType

def normalize_tag(name: str) -> str:
    """
    Normalize a tag name for comparison:
    1. Lowercase
    2. Replace _ and - with space
    3. Remove special characters (preserve numbers)
    4. Collapse whitespace
    """
    if not name:
        return ""
    
    # Lowercase
    text = name.lower()
    
    # Replace separators with space
    text = re.sub(r'[_\-]+', ' ', text)
    
    # Remove non-alphanumeric (keep spaces)
    text = re.sub(r'[^a-z0-9\s]', '', text)
    
    # Collapse whitespace
    text = re.sub(r'\s+', ' ', text).strip()
    
    return text

def classify_tag_type(name: str) -> TagType:
    """
    Classify tag type based on heuristic rules.
    """
    if not name:
        return TagType.UNKNOWN
        
    normalized = normalize_tag(name)
    words = name.split()
    
    # Check for Year (Event)
    if re.search(r'\b(19|20)\d{2}\b', name):
        return TagType.EVENT
        
    # Check for Product (contains numbers mixed with letters or specific patterns)
    # E.g., "iPhone 15", "R9 290"
    if re.search(r'\d', name) and not re.search(r'\b(19|20)\d{2}\b', name):
         # If it has numbers but not a year, likely product or precise entity
        return TagType.PRODUCT

    # Check for Person (2-3 Capitalized Words)
    # Heuristic: mostly title case, 2-3 words, no numbers
    is_title_case = all(w[0].isupper() for w in words if w)
    if is_title_case and 2 <= len(words) <= 3 and not re.search(r'\d', name):
        return TagType.PERSON
        
    # Abstract (Single word, usually lowercase or simple)
    if len(words) == 1 and not re.search(r'\d', name):
        return TagType.ABSTRACT
        
    return TagType.UNKNOWN
