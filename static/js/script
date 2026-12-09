document.addEventListener("DOMContentLoaded", function () {
  document.querySelectorAll("[data-confirm]").forEach(function (element) {
    element.addEventListener("click", function (event) {
      if (!window.confirm(element.dataset.confirm)) event.preventDefault();
    });
  });

  var listingType = document.getElementById("listing_type");
  var priceField = document.getElementById("priceField");
  var exchangeField = document.getElementById("exchangeField");

  function updateListingFields() {
    if (!listingType) return;
    var isSale = listingType.value === "Sale";
    var isExchange = listingType.value === "Exchange";
    if (priceField) priceField.classList.toggle("d-none", !isSale);
    if (exchangeField) exchangeField.classList.toggle("d-none", !isExchange);
    var exchangeInput = document.getElementById("exchange_preference");
    if (exchangeInput) exchangeInput.required = isExchange;
  }

  if (listingType) {
    listingType.addEventListener("change", updateListingFields);
    updateListingFields();
  }
});
