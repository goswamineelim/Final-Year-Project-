#ifndef UAV_ENDURANCE_SCHEDULER_H
#define UAV_ENDURANCE_SCHEDULER_H

#include "ns3/nr-mac-scheduler-ofdma-pf.h"

#include <unordered_map>
#include <unordered_set>

namespace ns3
{

/**
 * The proposed scheduler: proportional fair among downloads that can finish before landing.
 *
 * Every AdmissionPeriod, and whenever a new file arrives, users are sorted by the time they
 * would need with the whole cell. Those that still fit in the flight time left are protected
 * and served first by PF; the others share what is left by PF. While every download fits, this
 * is plain PF. It matches the "count" objective of src/uavsched/schedulers/endurance.py.
 */
class NrMacSchedulerOfdmaEndurance : public NrMacSchedulerOfdmaPF
{
  public:
    static TypeId GetTypeId();

    /// Flight time left, from the battery alone.
    Time GetRemaining() const;

  protected:
    BeamSymbolMap AssignDLRBG(uint32_t symAvail, const ActiveUeMap& activeDl) const override;

    std::function<bool(const UePtrAndBufferReq& lhs, const UePtrAndBufferReq& rhs)>
    GetUeCompareDlFn() const override;

  private:
    struct UserState
    {
        double rateBps{0};     //!< smoothed rate if the user had the whole cell
        uint32_t lastQueue{0}; //!< bytes, to notice a new file
    };

    void UpdateRates(const ActiveUeMap& activeDl, bool cqiTick) const;
    void Admit(const ActiveUeMap& activeDl) const;

    double m_usableEnergyJ{0};
    double m_powerW{0};
    Time m_takeOff;
    Time m_admissionPeriod;
    Time m_ratePeriod;
    double m_safetyMargin{0};
    double m_rateSmoothing{0};
    double m_symbolsPerSecond{0};

    // The base class calls the scheduling functions as const, as its own schedulers do.
    mutable std::unordered_map<uint16_t, UserState> m_users;
    mutable std::unordered_set<uint16_t> m_protected;
    mutable Time m_lastAdmission{Seconds(-1)};
    mutable Time m_lastRateUpdate{Seconds(-1)};
};

} // namespace ns3

#endif
