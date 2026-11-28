def merge_intervals(intervals):
    if not intervals:
        return []
    
    # Sort intervals by the start time
    intervals.sort(key=lambda x: x[0])
    
    merged = [intervals[0]]
    
    for current in intervals[1:]:
        last_merged = merged[-1]
        
        # Check if the current interval overlaps with the last merged interval
        if current[0] <= last_merged[1]:
            # Merge the intervals
            merged[-1] = [last_merged[0], max(last_merged[1], current[1])]
        else:
            # Add the current interval to the merged list
            merged.append(current)
    
    return merged
