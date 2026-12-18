local function sectionsForTopOfDialog(f, propertyTable)
  return {
    {
      title = "LR Style Companion",
      f:static_text({
        title = "Version 0.1.0",
      }),
      f:static_text({
        title = "M0b status: unverified. Real Lightroom Classic validation has not been completed.",
      }),
    },
  }
end

return {
  sectionsForTopOfDialog = sectionsForTopOfDialog,
}
